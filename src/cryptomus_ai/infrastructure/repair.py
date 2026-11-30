"""Bounded current state repair from the append only event log."""

import json
from decimal import Decimal

from sqlalchemy import Integer, select
from sqlalchemy.orm import Session

from cryptomus_ai.config import Settings
from cryptomus_ai.domain.data_model import EventType, SequenceGapError
from cryptomus_ai.infrastructure.db import create_database_engine
from cryptomus_ai.infrastructure.models import (
    ROW_TYPES,
    DecimalText,
    EventRow,
)

MUTABLE_COLUMNS: dict[str, frozenset[str]] = {
    "run": frozenset({"status", "stopped_at"}),
    "config_version": frozenset({"approved_at", "approval_ref"}),
    "order": frozenset(
        {
            "status",
            "placed_at",
            "provider_reference",
            "claim_owner",
            "attempt_count",
            "next_retry_at",
            "last_error",
            "duplicate_of_order_id",
        }
    ),
    "position": frozenset({"status", "close_event_id", "exit_price", "closed_at", "pnl"}),
    "alert": frozenset({"status", "sent_at", "error"}),
}

STATUS_BY_EVENT: dict[EventType, str] = {
    EventType.RUN_STARTED: "running",
    EventType.RUN_STOPPED: "stopped",
    EventType.RUN_FAILED: "failed",
    EventType.ORDER_PENDING: "pending",
    EventType.ORDER_PLACED: "placed",
    EventType.ORDER_FILLED: "filled",
    EventType.ORDER_REJECTED: "rejected",
    EventType.ORDER_CANCELLED: "cancelled",
    EventType.POSITION_OPENED: "open",
    EventType.POSITION_CLOSED: "closed",
    EventType.POSITION_STOPPED_OUT: "stopped out",
    EventType.ALERT_QUEUED: "queued",
    EventType.ALERT_SENT: "sent",
    EventType.ALERT_FAILED: "failed",
}


def _convert(column_type: object, value: object) -> object:
    if value is None:
        return None
    if isinstance(column_type, DecimalText):
        return Decimal(str(value))
    if isinstance(column_type, Integer):
        return int(str(value))
    return str(value)


def _apply_event(
    session: Session, event_type: str, entity_type: str, entity_id: str, payload: str
) -> None:
    columns = MUTABLE_COLUMNS.get(entity_type)
    row_type = ROW_TYPES.get(entity_type)
    if columns is None or row_type is None:
        return
    row = session.get(row_type, entity_id)
    if row is None:
        return
    values = json.loads(payload)
    if not isinstance(values, dict):
        return
    expected_status = STATUS_BY_EVENT.get(EventType(event_type))
    if expected_status is not None and "status" in columns:
        if row.status != expected_status:
            row.status = expected_status
            session.add(row)
    mapper_columns = {column.key: column for column in row.__table__.columns}
    changed = False
    for key in columns:
        if key not in values or key not in mapper_columns:
            continue
        if key == "status" and expected_status is not None:
            continue
        converted = _convert(mapper_columns[key].type, values[key])
        if getattr(row, key) != converted:
            setattr(row, key, converted)
            changed = True
    if changed:
        session.add(row)


def repair_current_state(settings: Settings, batch_size: int = 500) -> None:
    """Replay mutable columns from events in bounded batches on a read connection."""
    engine = create_database_engine(settings.database_url)
    last_sequence = 0
    try:
        while True:
            with Session(engine) as reader:
                rows = reader.execute(
                    select(
                        EventRow.sequence,
                        EventRow.event_type,
                        EventRow.entity_type,
                        EventRow.entity_id,
                        EventRow.payload,
                    )
                    .where(EventRow.sequence > last_sequence)
                    .order_by(EventRow.sequence)
                    .limit(batch_size)
                ).all()
            if not rows:
                return
            expected = last_sequence + 1
            with Session(engine) as writer:
                for sequence, event_type, entity_type, entity_id, payload in rows:
                    if sequence != expected:
                        raise SequenceGapError(
                            f"event sequence gap before {expected}, found {sequence}"
                        )
                    expected += 1
                    _apply_event(writer, event_type, entity_type, entity_id, payload)
                writer.commit()
            last_sequence = rows[-1][0]
    finally:
        engine.dispose()
