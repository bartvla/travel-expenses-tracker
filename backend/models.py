import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    JSON,
    Index,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


class Trips(Base):
    __tablename__ = "trips"
    __table_args__ = (
        CheckConstraint(
            "end_date IS NULL OR end_date >= start_date", name="ck_trips_date_order"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    destination: Mapped[str | None] = mapped_column(String(120))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(3))
    budget: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    expenses: Mapped[list["Expenses"]] = relationship(
        back_populates="trip", cascade="all, delete-orphan"
    )

class Expenses(Base):
    __tablename__ = "expenses"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_expenses_amount_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    trip_id: Mapped[int] = mapped_column(
        ForeignKey("trips.id", ondelete="CASCADE"), index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    spent_on: Mapped[date] = mapped_column(Date)
    description: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    trip: Mapped["Trips"] = relationship(back_populates="expenses")


class AlertRule(enum.StrEnum):
    """Regula progowa, ktora wygenerowala alert."""

    BUDGET_WARNING = "budget_warning"
    BUDGET_EXCEEDED = "budget_exceeded"
    LARGE_EXPENSE = "large_expense"
    DAILY_SPIKE = "daily_spike"


class AlertSeverity(enum.StrEnum):
    """Waznosc alertu - steruje kolorem w UI."""

    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


def _enum_column(enum_type: type[enum.StrEnum], name: str) -> Enum:
    """Typ ENUM w bazie trzymajacy wartosci (budget_warning), nie nazwy (BUDGET_WARNING)."""
    return Enum(
        enum_type,
        name=name,
        values_callable=lambda members: [member.value for member in members],
    )


class Alerts(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        # Czesciowy indeks unikalny: dla danej podrozy moze istniec tylko jeden
        # NIEPOTWIERDZONY alert z danej reguly. Bez tego kazdy kolejny wydatek po
        # przekroczeniu budzetu tworzylby nowy alert. Ograniczenie stoi w bazie,
        # a nie w kodzie, bo przy kilku replikach backendu (--scale backend=N)
        # sprawdzenie "czy juz istnieje" w Pythonie przegrywa wyscig miedzy
        # rownoleglymi zadaniami. Potwierdzenie alertu zwalnia miejsce.
        Index(
            "uq_alerts_open_per_rule",
            "trip_id",
            "rule",
            unique=True,
            postgresql_where=text("acknowledged_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    trip_id: Mapped[int] = mapped_column(
        ForeignKey("trips.id", ondelete="CASCADE"), index=True
    )
    # Wydatek, ktory wyzwolil alert. Po jego usunieciu alert zostaje, ale traci
    # wskazanie - sam fakt przekroczenia progu nadal mial miejsce.
    expense_id: Mapped[int | None] = mapped_column(
        ForeignKey("expenses.id", ondelete="SET NULL")
    )
    rule: Mapped[AlertRule] = mapped_column(_enum_column(AlertRule, "alert_rule"))
    severity: Mapped[AlertSeverity] = mapped_column(
        _enum_column(AlertSeverity, "alert_severity")
    )
    message: Mapped[str] = mapped_column(String(255))
    # Co zmierzono i czego nie wolno bylo przekroczyc - dzieki temu alert da sie
    # zrozumiec bez ponownego liczenia czegokolwiek.
    observed_value: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    threshold_value: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    trip: Mapped["Trips"] = relationship()
    expense: Mapped["Expenses | None"] = relationship()


class EntityType(enum.StrEnum):
    """Rodzaj rekordu, ktorego dotyczy wpis historii."""

    TRIP = "trip"
    EXPENSE = "expense"
    ALERT = "alert"


class ChangeAction(enum.StrEnum):
    """Co stalo sie z rekordem."""

    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"


class ChangeHistory(Base):
    """Historia zmian: kto i kiedy dodal, zmienil lub usunal rekord.

    Jedna tabela dla wszystkich zasobow (asocjacja polimorficzna): rekord
    wskazuje para (entity_type, entity_id). Celowo BEZ klucza obcego - historia
    musi przetrwac usuniecie rekordu, a FK z ON DELETE CASCADE skasowalby ja
    razem z nim, z SET NULL zgubilby wskazanie.

    trip_id to podroz, do ktorej rekord nalezy (dla podrozy - ona sama).
    Pozwala pokazac pelna historie podrozy razem z jej wydatkami i alertami.
    """

    __tablename__ = "change_history"
    __table_args__ = (
        Index("ix_change_history_entity", "entity_type", "entity_id"),
        Index("ix_change_history_trip", "trip_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[EntityType] = mapped_column(
        _enum_column(EntityType, "history_entity_type")
    )
    entity_id: Mapped[int]
    trip_id: Mapped[int]
    action: Mapped[ChangeAction] = mapped_column(
        _enum_column(ChangeAction, "history_action")
    )
    changed_by: Mapped[str] = mapped_column(String(80))
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # {"pole": {"old": ..., "new": ...}} - tylko pola, ktore sie zmienily.
    # JSONB w Postgresie; wariant JSON pozwala uruchomic testy na SQLite.
    changes: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
