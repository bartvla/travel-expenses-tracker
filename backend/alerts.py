"""Silnik regul progowych - detekcja anomalii w wydatkach.

Przeplyw jest zdarzeniowy: endpoint zapisujacy wydatek nie liczy niczego sam,
tylko zglasza zdarzenie przez process_expense_event(). Tutaj zdarzenie
przechodzi przez liste niezaleznych regul, a kazde naruszenie ladu w tabeli
alerts. Dzieki temu dodanie nowej reguly nie wymaga dotykania endpointow.
"""

import os
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

import models
from history import SYSTEM, record
from metrics import alerts_created_total

CENTS = Decimal("0.01")


def _threshold(name: str, default: str) -> Decimal:
    """Prog czytany ze zmiennej srodowiskowej, zeby dalo sie go zmienic bez rebuildu."""
    return Decimal(os.getenv(name, default))


# Udzial wydanego budzetu, przy ktorym ostrzegamy, i przy ktorym alarmujemy.
BUDGET_WARN_RATIO = _threshold("ALERT_BUDGET_WARN_RATIO", "0.8")
BUDGET_RATIO = _threshold("ALERT_BUDGET_RATIO", "1.0")
# Udzial budzetu, powyzej ktorego pojedynczy wydatek uznajemy za duzy.
LARGE_EXPENSE_SHARE = _threshold("ALERT_LARGE_EXPENSE_SHARE", "0.4")
# Ile razy dzienna suma moze przekroczyc srednia dzienna stawke z budzetu.
DAILY_SPIKE_FACTOR = _threshold("ALERT_DAILY_SPIKE_FACTOR", "3.0")


@dataclass(frozen=True)
class ExpenseEvent:
    """Zdarzenie: w podrozy pojawil sie albo zmienil wydatek.

    Sumy sa policzone raz, przed sprawdzeniem regul - kazda z nich dostaje
    gotowy kontekst zamiast odpytywac baze samodzielnie.
    """

    trip: models.Trips
    expense: models.Expenses
    total_spent: Decimal
    day_total: Decimal


@dataclass(frozen=True)
class Violation:
    """Naruszenie progu zwrocone przez regule."""

    rule: models.AlertRule
    severity: models.AlertSeverity
    message: str
    observed: Decimal
    threshold: Decimal


def _rule_budget(event: ExpenseEvent) -> Violation | None:
    """Suma wydatkow wzgledem budzetu podrozy.

    Zwraca najwyzej jedno naruszenie - przekroczenie ma pierwszenstwo przed
    ostrzezeniem, zeby obie reguly nie odpalily na tym samym wydatku.
    """
    if event.trip.budget is None:
        return None

    currency = event.trip.currency
    limit = (event.trip.budget * BUDGET_RATIO).quantize(CENTS)
    if event.total_spent > limit:
        return Violation(
            rule=models.AlertRule.BUDGET_EXCEEDED,
            severity=models.AlertSeverity.CRITICAL,
            message=(
                f"Budzet przekroczony: wydano {event.total_spent} {currency} "
                f"przy budzecie {limit} {currency}."
            ),
            observed=event.total_spent,
            threshold=limit,
        )

    warn_limit = (event.trip.budget * BUDGET_WARN_RATIO).quantize(CENTS)
    if event.total_spent >= warn_limit:
        return Violation(
            rule=models.AlertRule.BUDGET_WARNING,
            severity=models.AlertSeverity.WARNING,
            message=(
                f"Wykorzystano juz {event.total_spent} {currency} z budzetu "
                f"{event.trip.budget} {currency}."
            ),
            observed=event.total_spent,
            threshold=warn_limit,
        )

    return None


def _rule_large_expense(event: ExpenseEvent) -> Violation | None:
    """Pojedynczy wydatek zjadajacy duza czesc budzetu."""
    if event.trip.budget is None:
        return None

    limit = (event.trip.budget * LARGE_EXPENSE_SHARE).quantize(CENTS)
    if event.expense.amount <= limit:
        return None

    return Violation(
        rule=models.AlertRule.LARGE_EXPENSE,
        severity=models.AlertSeverity.WARNING,
        message=(
            f"Duzy wydatek: {event.expense.amount} {event.trip.currency} to ponad "
            f"{LARGE_EXPENSE_SHARE:.0%} budzetu podrozy."
        ),
        observed=event.expense.amount,
        threshold=limit,
    )


def _rule_daily_spike(event: ExpenseEvent) -> Violation | None:
    """Jeden dzien znacznie drozszy niz srednia dzienna stawka z budzetu."""
    trip = event.trip
    if trip.budget is None or trip.end_date is None:
        return None

    days = Decimal((trip.end_date - trip.start_date).days + 1)
    if days < 1:
        return None

    limit = (trip.budget / days * DAILY_SPIKE_FACTOR).quantize(CENTS)
    if event.day_total <= limit:
        return None

    return Violation(
        rule=models.AlertRule.DAILY_SPIKE,
        severity=models.AlertSeverity.WARNING,
        message=(
            f"Skok wydatkow {event.expense.spent_on}: {event.day_total} "
            f"{trip.currency} przy sredniej dziennej {(trip.budget / days).quantize(CENTS)} "
            f"{trip.currency}."
        ),
        observed=event.day_total,
        threshold=limit,
    )


RULES = (_rule_budget, _rule_large_expense, _rule_daily_spike)


def _build_event(
    db: Session, trip: models.Trips, expense: models.Expenses
) -> ExpenseEvent:
    """Dolicza sumy potrzebne regulom: calosc podrozy i dzien wydatku."""
    total_spent = db.scalar(
        select(func.coalesce(func.sum(models.Expenses.amount), 0)).where(
            models.Expenses.trip_id == trip.id
        )
    )
    day_total = db.scalar(
        select(func.coalesce(func.sum(models.Expenses.amount), 0)).where(
            models.Expenses.trip_id == trip.id,
            models.Expenses.spent_on == expense.spent_on,
        )
    )
    return ExpenseEvent(
        trip=trip,
        expense=expense,
        total_spent=Decimal(total_spent),
        day_total=Decimal(day_total),
    )


def _store(
    db: Session, trip: models.Trips, expense: models.Expenses, violation: Violation
) -> models.Alerts | None:
    """Zapisuje alert, o ile taki otwarty jeszcze nie istnieje.

    ON CONFLICT DO NOTHING opiera sie o czesciowy indeks uq_alerts_open_per_rule.
    Decyzje o duplikacie podejmuje baza, wiec jest poprawna takze wtedy, gdy dwa
    rownolegle zadania trafia na dwie rozne repliki backendu. Zwraca None, gdy
    alert juz byl otwarty.
    """
    stmt = (
        insert(models.Alerts)
        .values(
            trip_id=trip.id,
            expense_id=expense.id,
            rule=violation.rule,
            severity=violation.severity,
            message=violation.message,
            observed_value=violation.observed,
            threshold_value=violation.threshold,
        )
        .on_conflict_do_nothing(
            index_elements=["trip_id", "rule"],
            index_where=text("acknowledged_at IS NULL"),
        )
        .returning(models.Alerts)
    )

    alert = db.scalars(stmt).first()
    if alert is not None:
        # Alert tworzy aplikacja, nie uzytkownik - w historii jako "system".
        record(db, alert, models.ChangeAction.CREATE, actor=SYSTEM)
    return alert


def process_expense_event(
    db: Session, trip: models.Trips, expense: models.Expenses
) -> list[models.Alerts]:
    """Przepuszcza zdarzenie przez wszystkie reguly i zapisuje naruszenia.

    Robi commit calej transakcji - takze niezatwierdzonego jeszcze wydatku
    i wpisu historii, ktore przygotowal endpoint. Licznik metryki rosnie
    dopiero po udanym commicie, wiec nie liczy alertow wycofanych z bazy.
    """
    event = _build_event(db, trip, expense)

    created: list[models.Alerts] = []
    for rule in RULES:
        violation = rule(event)
        if violation is None:
            continue
        alert = _store(db, trip, expense, violation)
        if alert is not None:
            created.append(alert)

    db.commit()
    for alert in created:
        alerts_created_total.labels(
            rule=alert.rule.value, severity=alert.severity.value
        ).inc()
    return created
