"""Historia zmian - "kto i kiedy zmienil, dodal lub usunal kazdy rekord".

Endpointy zmieniajace dane wolaja record() PRZED db.commit(). Wpis historii
trafia wiec do tej samej transakcji co sama zmiana: albo zapisuja sie oba,
albo zaden. Nie da sie zmienic rekordu bez sladu w historii ani zostawic
wpisu o zmianie, ktora sie nie udala.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy import inspect
from sqlalchemy.orm import Session

import models

# Kto zmienil. Aplikacja jest jednoosobowa i nie ma logowania, wiec wystarczy
# odroznic zmiany uzytkownika (przez API) od zmian aplikacji (alert z reguly).
USER = "użytkownik"
SYSTEM = "system"

# Pola, ktore nadaje baza i ktore nigdy sie nie zmieniaja - nie ma sensu ich logowac.
SKIPPED_FIELDS = {"id", "created_at"}

_ENTITY_TYPES: dict[type, models.EntityType] = {
    models.Trips: models.EntityType.TRIP,
    models.Expenses: models.EntityType.EXPENSE,
    models.Alerts: models.EntityType.ALERT,
}


def _json_value(value: Any) -> Any:
    """Wartosc kolumny w postaci, ktora da sie zapisac w JSON."""
    if isinstance(value, Decimal):
        # Wszystkie kwoty maja 2 miejsca po przecinku. Bez normalizacji
        # Decimal("2400") z zadania i Decimal("2400.00") z bazy wygladalyby
        # na zmiane wartosci.
        return f"{value:.2f}"
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def snapshot(obj: models.Base) -> dict[str, Any]:
    """Stan rekordu: wartosci wszystkich kolumn poza SKIPPED_FIELDS."""
    return {
        attr.key: _json_value(getattr(obj, attr.key))
        for attr in inspect(obj).mapper.column_attrs
        if attr.key not in SKIPPED_FIELDS
    }


def _diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Tylko pola, ktore sie roznia: {"pole": {"old": ..., "new": ...}}."""
    keys = list(before) + [key for key in after if key not in before]
    return {
        key: {"old": before.get(key), "new": after.get(key)}
        for key in keys
        if before.get(key) != after.get(key)
    }


def record(
    db: Session,
    obj: models.Base,
    action: models.ChangeAction,
    before: dict[str, Any] | None = None,
    actor: str = USER,
) -> models.ChangeHistory:
    """Dodaje wpis historii do sesji. Commit robi wywolujacy, razem ze zmiana.

    - CREATE: wywolac po db.add(obj); id zostanie nadane przez flush.
    - UPDATE: przekazac before=snapshot(obj) zrobiony PRZED zmiana pol.
    - DELETE: wywolac PRZED db.delete(obj), poki rekord ma jeszcze wartosci.
    """
    if obj.id is None:
        db.flush()

    if action is models.ChangeAction.CREATE:
        changes = _diff({}, snapshot(obj))
    elif action is models.ChangeAction.UPDATE:
        changes = _diff(before or {}, snapshot(obj))
    else:
        changes = _diff(snapshot(obj), {})

    entity_type = _ENTITY_TYPES[type(obj)]
    trip_id = obj.id if entity_type is models.EntityType.TRIP else obj.trip_id

    entry = models.ChangeHistory(
        entity_type=entity_type,
        entity_id=obj.id,
        trip_id=trip_id,
        action=action,
        changed_by=actor,
        changes=changes,
    )
    db.add(entry)
    return entry
