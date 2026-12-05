from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db

router = APIRouter(prefix="/api", tags=["history"])

DbSession = Annotated[Session, Depends(get_db)]


def _history_or_404(
    db: Session, condition, model: type[models.Base], record_id: int, detail: str
) -> list[models.ChangeHistory]:
    """Historia rekordu, od najnowszej zmiany. 404 tylko gdy rekord nigdy nie istnial.

    Usuniety rekord nadal ma historie (z wpisem "delete" na gorze), wiec
    zwracamy ja mimo braku rekordu. Istniejacy rekord bez wpisow (np. z danych
    startowych) daje pusta liste, a nie 404.
    """
    stmt = (
        select(models.ChangeHistory)
        .where(condition)
        .order_by(models.ChangeHistory.changed_at.desc(), models.ChangeHistory.id.desc())
    )
    entries = list(db.scalars(stmt))
    if not entries and db.get(model, record_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=detail)
    return entries


@router.get("/trips/{trip_id}/history", response_model=list[schemas.HistoryRead])
def trip_history(trip_id: int, db: DbSession) -> list[models.ChangeHistory]:
    """GET historia podrozy razem z jej wydatkami i alertami."""
    condition = models.ChangeHistory.trip_id == trip_id
    return _history_or_404(db, condition, models.Trips, trip_id, "Podroz nie istnieje")


@router.get("/expenses/{expense_id}/history", response_model=list[schemas.HistoryRead])
def expense_history(expense_id: int, db: DbSession) -> list[models.ChangeHistory]:
    """GET historia jednego wydatku."""
    condition = (models.ChangeHistory.entity_type == models.EntityType.EXPENSE) & (
        models.ChangeHistory.entity_id == expense_id
    )
    return _history_or_404(db, condition, models.Expenses, expense_id, "Wydatek nie istnieje")
