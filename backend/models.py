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


def _enum_column(enum_type: type[enum.StrEnum], name: str) -> Enum:
    """Typ ENUM w bazie trzymajacy wartosci (create), nie nazwy (CREATE)."""
    return Enum(
        enum_type,
        name=name,
        values_callable=lambda members: [member.value for member in members],
    )


class Alerts(Base):
    """Alert: suma wydatkow podrozy przekroczyla prog budzetu (patrz alerts.py)."""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    trip_id: Mapped[int] = mapped_column(
        ForeignKey("trips.id", ondelete="CASCADE"), index=True
    )
    message: Mapped[str] = mapped_column(String(255))
    # NULL = alert otwarty; data = uzytkownik go potwierdzil.
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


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
