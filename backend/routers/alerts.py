from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from history import record, snapshot
from routers.trips import get_trip_or_404

router = APIRouter(prefix="/api", tags=["alerts"])

DbSession = Annotated[Session, Depends(get_db)]


def get_alert_or_404(alert_id: int, db: Session) -> models.Alerts:
    """Wspolny lookup dla endpointow operujacych na jednym alercie."""
    alert = db.get(models.Alerts, alert_id)
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Alert nie istnieje")
    return alert


def _query_alerts(
    db: Session,
    trip_id: int | None = None,
    rule: models.AlertRule | None = None,
    open_only: bool = False,
) -> list[models.Alerts]:
    """Lista alertow z filtrami, od najnowszego."""
    stmt = select(models.Alerts)
    if trip_id is not None:
        stmt = stmt.where(models.Alerts.trip_id == trip_id)
    if rule is not None:
        stmt = stmt.where(models.Alerts.rule == rule)
    if open_only:
        stmt = stmt.where(models.Alerts.acknowledged_at.is_(None))
    stmt = stmt.order_by(models.Alerts.created_at.desc(), models.Alerts.id.desc())
    return list(db.scalars(stmt))


@router.get("/alerts", response_model=list[schemas.AlertRead])
def list_alerts(
    db: DbSession,
    trip_id: Annotated[int | None, Query()] = None,
    rule: Annotated[models.AlertRule | None, Query()] = None,
    open_only: Annotated[bool, Query()] = False,
) -> list[models.Alerts]:
    """GET lista alertow, z filtrowaniem po podrozy, regule i stanie."""
    return _query_alerts(db, trip_id=trip_id, rule=rule, open_only=open_only)


@router.get("/alerts/{alert_id}", response_model=schemas.AlertRead)
def get_alert(alert_id: int, db: DbSession) -> models.Alerts:
    """GET pojedynczy alert. Nieistniejace id -> 404."""
    return get_alert_or_404(alert_id, db)


@router.get("/trips/{trip_id}/alerts", response_model=list[schemas.AlertRead])
def list_trip_alerts(
    trip_id: int,
    db: DbSession,
    open_only: Annotated[bool, Query()] = False,
) -> list[models.Alerts]:
    """GET alerty jednej podrozy."""
    get_trip_or_404(trip_id, db)
    return _query_alerts(db, trip_id=trip_id, open_only=open_only)


@router.patch("/alerts/{alert_id}/acknowledge", response_model=schemas.AlertRead)
def acknowledge_alert(alert_id: int, db: DbSession) -> models.Alerts:
    """PATCH zamyka alert.

    Zwolnienie miejsca w czesciowym indeksie uq_alerts_open_per_rule sprawia, ze
    ta sama regula moze zadzialac dla tej podrozy ponownie. Powtorne
    potwierdzenie nie zmienia juz zapisanej daty.
    """
    alert = get_alert_or_404(alert_id, db)
    if alert.acknowledged_at is None:
        before = snapshot(alert)
        alert.acknowledged_at = datetime.now(UTC)
        record(db, alert, models.ChangeAction.UPDATE, before=before)
        db.commit()
        db.refresh(alert)
    return alert


@router.delete("/alerts/{alert_id}", status_code=200)
def delete_alert(alert_id: int, db: DbSession) -> dict[str, int]:
    """DELETE pojedynczy alert."""
    alert = get_alert_or_404(alert_id, db)
    record(db, alert, models.ChangeAction.DELETE)
    db.delete(alert)
    db.commit()
    return {"Succesfully deleted ID": alert_id}
