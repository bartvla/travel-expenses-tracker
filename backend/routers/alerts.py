from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

import models
import schemas
from database import get_db
from history import record, snapshot

router = APIRouter(prefix="/api/alerts", tags=["alerts"])

DbSession = Annotated[Session, Depends(get_db)]


@router.get("", response_model=list[schemas.AlertRead])
def list_alerts(
    db: DbSession, open_only: Annotated[bool, Query()] = False
) -> list[models.Alerts]:
    """GET lista alertow od najnowszego; open_only=true pomija potwierdzone."""
    stmt = select(models.Alerts).order_by(models.Alerts.id.desc())
    if open_only:
        stmt = stmt.where(models.Alerts.acknowledged_at.is_(None))
    return list(db.scalars(stmt))


@router.patch("/{alert_id}/acknowledge", response_model=schemas.AlertRead)
def acknowledge_alert(alert_id: int, db: DbSession) -> models.Alerts:
    """PATCH potwierdza (zamyka) alert. Ponowne potwierdzenie niczego nie zmienia.

    Po potwierdzeniu regula moze utworzyc dla tej podrozy nowy alert.
    """
    alert = db.get(models.Alerts, alert_id)
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Alert nie istnieje")
    if alert.acknowledged_at is None:
        before = snapshot(alert)
        alert.acknowledged_at = datetime.now(UTC)
        record(db, alert, models.ChangeAction.UPDATE, before=before)
        db.commit()
        db.refresh(alert)
    return alert
