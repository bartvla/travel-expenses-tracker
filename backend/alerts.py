"""Detekcja anomalii: prosta regula progowa na budzecie podrozy.

Zapis wydatku (POST lub PUT) jest zdarzeniem - endpoint wywoluje check_budget(),
ktora liczy sume wydatkow podrozy i porownuje ja z progiem. Przekroczenie
progu konczy sie nowym wierszem w tabeli alerts.
"""

import os
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

import models
from history import SYSTEM, record

# Prog jako ulamek budzetu: 1.0 = alert po przekroczeniu calego budzetu.
BUDGET_RATIO = Decimal(os.getenv("ALERT_BUDGET_RATIO", "1.0"))
CENTS = Decimal("0.01")


def check_budget(db: Session, trip: models.Trips) -> models.Alerts | None:
    """Tworzy alert, gdy suma wydatkow podrozy przekroczy prog. Commit robi wywolujacy.

    Podroz bez budzetu nie ma progu. Dopoki poprzedni alert podrozy nie jest
    potwierdzony, nowy nie powstaje - inaczej kazdy kolejny wydatek po
    przekroczeniu budzetu dokladalby nastepny, taki sam alert.
    """
    if trip.budget is None:
        return None

    limit = (trip.budget * BUDGET_RATIO).quantize(CENTS)
    spent = db.scalar(
        select(func.coalesce(func.sum(models.Expenses.amount), 0)).where(
            models.Expenses.trip_id == trip.id
        )
    )
    spent = Decimal(spent).quantize(CENTS)
    if spent <= limit:
        return None

    open_alert = db.scalar(
        select(models.Alerts.id).where(
            models.Alerts.trip_id == trip.id, models.Alerts.acknowledged_at.is_(None)
        )
    )
    if open_alert is not None:
        return None

    alert = models.Alerts(
        trip_id=trip.id,
        message=(
            f"Budzet przekroczony: wydano {spent} {trip.currency} "
            f"przy progu {limit} {trip.currency}."
        ),
    )
    db.add(alert)
    record(db, alert, models.ChangeAction.CREATE, actor=SYSTEM)
    return alert
