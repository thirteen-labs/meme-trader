"""SQLAlchemy implementation of the append only data model ports."""

import json
import random
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from cryptomus_ai.application import schemas as s
from cryptomus_ai.domain import data_model as rules
from cryptomus_ai.infrastructure.models import (
    AlertRow,
    Base,
    CandidateRow,
    ConfigVersionRow,
    DecisionRow,
    EventRow,
    OrderRow,
    PositionRow,
    RunRow,
    ScoreRow,
    TradeRow,
)

MAX_LIMIT = rules.MAX_PAGE_LIMIT
DEFAULT_LIMIT = rules.DEFAULT_PAGE_LIMIT
MAX_WRITES = 3


def _model_dump(record: s.BoundaryModel) -> dict[str, Any]:
    dumped = record.model_dump(mode="json")
    if not isinstance(dumped, dict):
        raise TypeError("boundary record did not dump to an object")
    return dumped


def _check_limit(limit: int) -> None:
    if not 1 <= limit <= MAX_LIMIT:
        raise ValueError("limit must be between 1 and 500")


def _parse_cursor(cursor: str | None, default: int) -> int:
    if cursor is None:
        return default
    value = int(cursor)
    if value < 0:
        raise ValueError("cursor must not be negative")
    return value


def _is_busy(error: OperationalError) -> bool:
    message = str(error.orig).lower()
    return "locked" in message or "busy" in message


def _event_record(row: EventRow) -> s.EventRecord:
    return s.EventRecord(
        event_id=row.event_id,
        event_key=row.event_key,
        sequence=row.sequence,
        run_id=row.run_id,
        entity_type=rules.EntityType(row.entity_type),
        entity_id=row.entity_id,
        event_type=rules.EventType(row.event_type),
        occurred_at=row.occurred_at,
        payload=json.loads(row.payload),
        payload_hash=row.payload_hash,
        idempotency_key=row.idempotency_key,
    )


def _run_record(row: RunRow) -> s.RunRecord:
    return s.RunRecord(
        run_id=row.run_id,
        mode=rules.TradingMode(row.mode),
        started_at=row.started_at,
        status=rules.RunStatus(row.status),
        app_version=row.app_version,
        config_version_id=row.config_version_id,
        stopped_at=row.stopped_at,
    )


def _config_record(row: ConfigVersionRow) -> s.ConfigVersionRecord:
    return s.ConfigVersionRecord(
        config_version_id=row.config_version_id,
        config_hash=row.config_hash,
        mode=rules.TradingMode(row.mode),
        caps_json=row.caps_json,
        created_at=row.created_at,
        approved_at=row.approved_at,
        approval_ref=row.approval_ref,
    )


def _candidate_record(row: CandidateRow) -> s.CandidateRecord:
    return s.CandidateRecord(
        candidate_id=row.candidate_id,
        run_id=row.run_id,
        event_id=row.event_id,
        candidate_key=row.candidate_key,
        token_mint=row.token_mint,
        symbol=row.symbol,
        chain=rules.Chain(row.chain),
        source=row.source,
        pool_address=row.pool_address,
        discovered_at=row.discovered_at,
        price=row.price,
        liquidity=row.liquidity,
        volume_24h=row.volume_24h,
        age_seconds=row.age_seconds,
        raw_payload=row.raw_payload,
    )


def _score_record(row: ScoreRow) -> s.ScoreRecord:
    return s.ScoreRecord(
        score_id=row.score_id,
        candidate_id=row.candidate_id,
        event_id=row.event_id,
        model=row.model,
        prompt_version=row.prompt_version,
        input_hash=row.input_hash,
        score=row.score,
        confidence=row.confidence,
        verdict=rules.ScoreVerdict(row.verdict),
        explanation=row.explanation,
        cost_usd=row.cost_usd,
        latency_ms=row.latency_ms,
        raw_response=row.raw_response,
    )


def _decision_record(row: DecisionRow) -> s.DecisionRecord:
    return s.DecisionRecord(
        decision_id=row.decision_id,
        run_id=row.run_id,
        candidate_id=row.candidate_id,
        event_id=row.event_id,
        action=rules.DecisionAction(row.action),
        reason=rules.DecisionReason(row.reason),
        caps_snapshot=row.caps_snapshot,
        score_id=row.score_id,
        provider_name=row.provider_name,
        provider_error=row.provider_error,
    )


def _order_record(row: OrderRow) -> s.OrderRecord:
    return s.OrderRecord(
        order_id=row.order_id,
        decision_id=row.decision_id,
        event_id=row.event_id,
        quote_id=row.quote_id,
        idempotency_key=row.idempotency_key,
        mode=rules.TradingMode(row.mode),
        side=rules.OrderSide(row.side),
        amount_in=row.amount_in,
        expected_amount_out=row.expected_amount_out,
        status=rules.OrderStatus(row.status),
        attempt_count=row.attempt_count,
        next_retry_at=row.next_retry_at,
        placed_at=row.placed_at,
        provider_reference=row.provider_reference,
        claim_owner=row.claim_owner,
        last_error=row.last_error,
        duplicate_of_order_id=row.duplicate_of_order_id,
    )


def _trade_record(row: TradeRow) -> s.TradeRecord:
    return s.TradeRecord(
        trade_id=row.trade_id,
        order_id=row.order_id,
        event_id=row.event_id,
        signature=row.signature,
        filled_amount_in=row.filled_amount_in,
        filled_amount_out=row.filled_amount_out,
        price=row.price,
        fee=row.fee,
        fee_asset=rules.FeeAsset(row.fee_asset),
        filled_at=row.filled_at,
        duplicate_of_trade_id=row.duplicate_of_trade_id,
    )


def _position_record(row: PositionRow) -> s.PositionRecord:
    return s.PositionRecord(
        position_id=row.position_id,
        run_id=row.run_id,
        trade_id=row.trade_id,
        open_event_id=row.open_event_id,
        token_mint=row.token_mint,
        amount=row.amount,
        entry_price=row.entry_price,
        status=rules.PositionStatus(row.status),
        close_event_id=row.close_event_id,
        exit_price=row.exit_price,
        stop_loss=row.stop_loss,
        take_profit=row.take_profit,
        pnl=row.pnl,
        closed_at=row.closed_at,
    )


def _alert_record(row: AlertRow) -> s.AlertRecord:
    return s.AlertRecord(
        alert_id=row.alert_id,
        run_id=row.run_id,
        event_id=row.event_id,
        event_type=rules.EventType(row.event_type),
        channel=rules.AlertChannel(row.channel),
        recipient_ref=row.recipient_ref,
        status=rules.AlertStatus(row.status),
        created_at=row.created_at,
        sent_at=row.sent_at,
        error=row.error,
    )


class _Writer:
    """Transactional writer that keeps each append and state change together."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def _append(
        self,
        event_type: rules.EventType,
        entity_type: rules.EntityType,
        entity_id: str,
        run_id: str,
        payload: dict[str, Any],
        idempotency_key: str | None = None,
        event_id: str | None = None,
    ) -> s.EventRecord:
        envelope = s.EventEnvelope(
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            run_id=run_id,
            occurred_at=rules.utc_now(),
            payload=payload,
            idempotency_key=idempotency_key,
        )
        sequence = self.session.scalar(select(func.coalesce(func.max(EventRow.sequence), 0) + 1))
        if sequence is None:
            raise RuntimeError("event sequence query returned no value")
        row = EventRow(
            event_id=event_id or rules.new_id(),
            event_key=rules.new_id(),
            sequence=sequence,
            run_id=envelope.run_id,
            entity_type=envelope.entity_type.value,
            entity_id=envelope.entity_id,
            event_type=envelope.event_type.value,
            occurred_at=rules.format_utc(envelope.occurred_at),
            payload=rules.canonical_json(envelope.payload),
            payload_hash=rules.hash_object(envelope.payload),
            idempotency_key=envelope.idempotency_key,
        )
        self.session.add(row)
        self.session.flush()
        return _event_record(row)

    def append_event(self, envelope: s.EventEnvelope) -> s.EventRecord:
        return self._append(
            envelope.event_type,
            envelope.entity_type,
            envelope.entity_id,
            envelope.run_id,
            envelope.payload,
            envelope.idempotency_key,
        )

    def add_config_version(
        self, record: s.ConfigVersionRecord, run_id: str
    ) -> s.ConfigVersionRecord:
        existing = self.session.scalar(
            select(ConfigVersionRow).where(ConfigVersionRow.config_hash == record.config_hash)
        )
        if existing is not None:
            self._append(
                rules.EventType.DUPLICATE_IGNORED,
                rules.EntityType.CONFIG_VERSION,
                existing.config_version_id,
                run_id,
                {
                    "duplicate_config_version_id": record.config_version_id,
                    "original_config_version_id": existing.config_version_id,
                },
            )
            return _config_record(existing)
        self.session.add(
            ConfigVersionRow(
                config_version_id=record.config_version_id,
                config_hash=record.config_hash,
                mode=record.mode.value,
                caps_json=record.caps_json,
                created_at=rules.format_utc(record.created_at),
                approved_at=None,
                approval_ref=None,
            )
        )
        self.session.flush()
        self._append(
            rules.EventType.CONFIG_VERSION_CREATED,
            rules.EntityType.CONFIG_VERSION,
            record.config_version_id,
            run_id,
            _model_dump(record),
        )
        return record

    def approve_config_version(
        self, config_version_id: str, approved_at: datetime, approval_ref: str
    ) -> s.ConfigVersionRecord:
        row = self.session.get(ConfigVersionRow, config_version_id)
        if row is None:
            raise rules.UnknownRunError("config version not found")
        row.approved_at = rules.format_utc(approved_at)
        row.approval_ref = rules.ensure_approval_ref(approval_ref)
        self.session.add(row)
        return _config_record(row)

    def add_run(self, record: s.RunRecord) -> s.RunRecord:
        self.session.add(
            RunRow(
                run_id=record.run_id,
                mode=record.mode.value,
                started_at=rules.format_utc(record.started_at),
                status=record.status.value,
                app_version=record.app_version,
                config_version_id=record.config_version_id,
                stopped_at=None,
            )
        )
        self.session.flush()
        return record

    def transition_run(
        self, run_id: str, target: rules.RunStatus, payload: dict[str, object]
    ) -> s.RunRecord:
        row = self.session.get(RunRow, run_id)
        if row is None:
            raise rules.UnknownRunError("run not found")
        current = rules.RunStatus(row.status)
        rules.ensure_transition(current.value, target.value, rules.RUN_TRANSITIONS)
        row.status = target.value
        if target in {rules.RunStatus.STOPPED, rules.RunStatus.FAILED}:
            row.stopped_at = rules.format_utc(rules.utc_now())
        self.session.add(row)
        self._append(
            rules.RUN_EVENTS[target],
            rules.EntityType.RUN,
            run_id,
            run_id,
            {**payload, **_model_dump(_run_record(row))},
        )
        return _run_record(row)

    def add_candidate(self, record: s.CandidateRecord) -> s.CandidateRecord:
        existing = self.session.scalar(
            select(CandidateRow).where(CandidateRow.candidate_key == record.candidate_key)
        )
        if existing is not None:
            self._append(
                rules.EventType.DUPLICATE_IGNORED,
                rules.EntityType.CANDIDATE,
                existing.candidate_id,
                record.run_id,
                {
                    "duplicate_candidate_id": record.candidate_id,
                    "original_candidate_id": existing.candidate_id,
                },
            )
            return _candidate_record(existing)
        self.session.add(
            CandidateRow(
                candidate_id=record.candidate_id,
                run_id=record.run_id,
                event_id=record.event_id,
                candidate_key=record.candidate_key,
                token_mint=record.token_mint,
                symbol=record.symbol,
                chain=record.chain.value,
                source=record.source,
                pool_address=record.pool_address,
                discovered_at=rules.format_utc(record.discovered_at),
                price=record.price,
                liquidity=record.liquidity,
                volume_24h=record.volume_24h,
                age_seconds=record.age_seconds,
                raw_payload=record.raw_payload,
            )
        )
        self.session.flush()
        self._append(
            rules.EventType.CANDIDATE_FOUND,
            rules.EntityType.CANDIDATE,
            record.candidate_id,
            record.run_id,
            _model_dump(record),
            event_id=record.event_id,
        )
        return record

    def add_score(self, record: s.ScoreRecord) -> s.ScoreRecord:
        rules.ensure_unit_interval(record.score)
        rules.ensure_unit_interval(record.confidence)
        self.session.add(
            ScoreRow(
                score_id=record.score_id,
                candidate_id=record.candidate_id,
                event_id=record.event_id,
                model=record.model,
                prompt_version=record.prompt_version,
                input_hash=record.input_hash,
                score=record.score,
                confidence=record.confidence,
                verdict=record.verdict.value,
                explanation=record.explanation,
                cost_usd=record.cost_usd,
                latency_ms=record.latency_ms,
                raw_response=record.raw_response,
            )
        )
        self.session.flush()
        self._append(
            rules.EventType.SCORE_CREATED,
            rules.EntityType.SCORE,
            record.score_id,
            self._run_id_for_candidate(record.candidate_id),
            _model_dump(record),
            event_id=record.event_id,
        )
        return record

    def _run_id_for_candidate(self, candidate_id: str) -> str:
        row = self.session.get(CandidateRow, candidate_id)
        if row is None:
            raise rules.UnknownRunError("candidate not found")
        return row.run_id

    def add_decision(self, record: s.DecisionRecord) -> s.DecisionRecord:
        self.session.add(
            DecisionRow(
                decision_id=record.decision_id,
                run_id=record.run_id,
                candidate_id=record.candidate_id,
                event_id=record.event_id,
                score_id=record.score_id,
                action=record.action.value,
                reason=record.reason.value,
                caps_snapshot=record.caps_snapshot,
                provider_name=record.provider_name,
                provider_error=record.provider_error,
            )
        )
        self.session.flush()
        self._append(
            rules.EventType.DECISION_MADE,
            rules.EntityType.DECISION,
            record.decision_id,
            record.run_id,
            _model_dump(record),
            event_id=record.event_id,
        )
        return record

    def add_order(self, record: s.OrderRecord) -> s.OrderRecord:
        existing = self.session.scalar(
            select(OrderRow).where(OrderRow.idempotency_key == record.idempotency_key)
        )
        if existing is not None:
            self._append(
                rules.EventType.DUPLICATE_IGNORED,
                rules.EntityType.ORDER,
                existing.order_id,
                self._run_id_for_decision(existing.decision_id),
                {
                    "duplicate_order_id": record.order_id,
                    "original_order_id": existing.order_id,
                },
            )
            return _order_record(existing)
        self.session.add(
            OrderRow(
                order_id=record.order_id,
                decision_id=record.decision_id,
                event_id=record.event_id,
                quote_id=record.quote_id,
                idempotency_key=record.idempotency_key,
                mode=record.mode.value,
                side=record.side.value,
                amount_in=record.amount_in,
                expected_amount_out=record.expected_amount_out,
                status=record.status.value,
                attempt_count=record.attempt_count,
                next_retry_at=None,
                placed_at=None,
                provider_reference=None,
                claim_owner=None,
                last_error=None,
                duplicate_of_order_id=record.duplicate_of_order_id,
            )
        )
        self.session.flush()
        self._append(
            rules.EventType.ORDER_PENDING,
            rules.EntityType.ORDER,
            record.order_id,
            self._run_id_for_decision(record.decision_id),
            _model_dump(record),
            event_id=record.event_id,
        )
        return record

    def _run_id_for_decision(self, decision_id: str) -> str:
        row = self.session.get(DecisionRow, decision_id)
        if row is None:
            raise rules.UnknownRunError("decision not found")
        return row.run_id

    def claim_order(
        self,
        order_id: str,
        owner: str,
        next_retry_at: datetime,
        last_error: str | None = None,
    ) -> s.OrderRecord:
        row = self.session.get(OrderRow, order_id)
        if row is None:
            raise rules.DuplicateRecordError("order not found")
        if row.status != rules.OrderStatus.PENDING.value:
            raise rules.InvalidTransitionError("only a pending order can be claimed")
        row.claim_owner = owner
        row.next_retry_at = rules.format_utc(next_retry_at)
        row.attempt_count += 1
        row.last_error = last_error
        self.session.add(row)
        return _order_record(row)

    def transition_order(
        self,
        order_id: str,
        target: rules.OrderStatus,
        payload: dict[str, object],
        *,
        placed_at: datetime | None = None,
        provider_reference: str | None = None,
        claim_owner: str | None = None,
        next_retry_at: datetime | None = None,
        last_error: str | None = None,
    ) -> s.OrderRecord:
        row = self.session.get(OrderRow, order_id)
        if row is None:
            raise rules.DuplicateRecordError("order not found")
        current = rules.OrderStatus(row.status)
        rules.ensure_transition(current.value, target.value, rules.ORDER_TRANSITIONS)
        if target is rules.OrderStatus.PLACED:
            row.status = target.value
            row.placed_at = rules.format_utc(placed_at or rules.utc_now())
            row.provider_reference = provider_reference
            row.claim_owner = claim_owner
            row.next_retry_at = (
                rules.format_utc(next_retry_at) if next_retry_at is not None else None
            )
            row.last_error = last_error
        elif target in {
            rules.OrderStatus.FILLED,
            rules.OrderStatus.REJECTED,
            rules.OrderStatus.CANCELLED,
        }:
            row.status = target.value
            row.last_error = last_error
        self.session.add(row)
        if target is rules.OrderStatus.FILLED:
            return _order_record(row)
        self._append(
            rules.ORDER_EVENTS[target],
            rules.EntityType.ORDER,
            order_id,
            self._run_id_for_decision(row.decision_id),
            {**payload, **_model_dump(_order_record(row))},
        )
        return _order_record(row)

    def add_trade(self, record: s.TradeRecord) -> s.TradeRecord:
        existing = self.session.scalar(
            select(TradeRow).where(TradeRow.signature == record.signature)
        )
        if existing is not None:
            self._append(
                rules.EventType.DUPLICATE_IGNORED,
                rules.EntityType.TRADE,
                existing.trade_id,
                self._run_id_for_order(existing.order_id),
                {
                    "duplicate_trade_id": record.trade_id,
                    "original_trade_id": existing.trade_id,
                },
            )
            return _trade_record(existing)
        self.session.add(
            TradeRow(
                trade_id=record.trade_id,
                order_id=record.order_id,
                event_id=record.event_id,
                signature=record.signature,
                filled_amount_in=record.filled_amount_in,
                filled_amount_out=record.filled_amount_out,
                price=record.price,
                fee=record.fee,
                fee_asset=record.fee_asset.value,
                filled_at=rules.format_utc(record.filled_at),
                duplicate_of_trade_id=record.duplicate_of_trade_id,
            )
        )
        self.session.flush()
        order = self.session.get(OrderRow, record.order_id)
        if order is None:
            raise rules.DuplicateRecordError("order not found")
        self._append(
            rules.EventType.ORDER_FILLED,
            rules.EntityType.ORDER,
            order.order_id,
            self._run_id_for_decision(order.decision_id),
            _model_dump(_order_record(order)),
            event_id=record.event_id,
        )
        return record

    def _run_id_for_order(self, order_id: str) -> str:
        order = self.session.get(OrderRow, order_id)
        if order is None:
            raise rules.UnknownRunError("order not found")
        return self._run_id_for_decision(order.decision_id)

    def open_position(
        self,
        record: s.PositionRecord,
        stop_loss: Decimal | None = None,
        take_profit: Decimal | None = None,
    ) -> s.PositionRecord:
        self.session.add(
            PositionRow(
                position_id=record.position_id,
                run_id=record.run_id,
                trade_id=record.trade_id,
                open_event_id=record.open_event_id,
                token_mint=record.token_mint,
                amount=record.amount,
                entry_price=record.entry_price,
                status=record.status.value,
                close_event_id=None,
                exit_price=None,
                stop_loss=stop_loss,
                take_profit=take_profit,
                pnl=None,
                closed_at=None,
            )
        )
        self.session.flush()
        self._append(
            rules.EventType.POSITION_OPENED,
            rules.EntityType.POSITION,
            record.position_id,
            record.run_id,
            _model_dump(record),
            event_id=record.open_event_id,
        )
        return record

    def close_position(
        self,
        position_id: str,
        target: rules.PositionStatus,
        exit_price: Decimal,
        pnl: Decimal,
        closed_at: datetime,
        payload: dict[str, object],
    ) -> s.PositionRecord:
        row = self.session.get(PositionRow, position_id)
        if row is None:
            raise rules.DuplicateRecordError("position not found")
        current = rules.PositionStatus(row.status)
        rules.ensure_transition(current.value, target.value, rules.POSITION_TRANSITIONS)
        event_id = rules.new_id()
        row.status = target.value
        row.close_event_id = event_id
        row.exit_price = exit_price
        row.pnl = pnl
        row.closed_at = rules.format_utc(closed_at)
        self.session.add(row)
        self._append(
            rules.POSITION_EVENTS[target],
            rules.EntityType.POSITION,
            position_id,
            row.run_id,
            {**payload, **_model_dump(_position_record(row))},
            event_id=event_id,
        )
        return _position_record(row)

    def add_alert(self, record: s.AlertRecord) -> s.AlertRecord:
        self.session.add(
            AlertRow(
                alert_id=record.alert_id,
                run_id=record.run_id,
                event_id=record.event_id,
                event_type=record.event_type.value,
                channel=record.channel.value,
                recipient_ref=record.recipient_ref,
                status=record.status.value,
                created_at=rules.format_utc(record.created_at),
                sent_at=None,
                error=None,
            )
        )
        self.session.flush()
        self._append(
            rules.EventType.ALERT_QUEUED,
            rules.EntityType.ALERT,
            record.alert_id,
            record.run_id,
            _model_dump(record),
            event_id=record.event_id,
        )
        return record

    def transition_alert(
        self,
        alert_id: str,
        target: rules.AlertStatus,
        payload: dict[str, object],
        *,
        sent_at: datetime | None = None,
        error: str | None = None,
    ) -> s.AlertRecord:
        row = self.session.get(AlertRow, alert_id)
        if row is None:
            raise rules.DuplicateRecordError("alert not found")
        current = rules.AlertStatus(row.status)
        rules.ensure_transition(current.value, target.value, rules.ALERT_TRANSITIONS)
        row.status = target.value
        row.sent_at = rules.format_utc(sent_at) if sent_at is not None else None
        row.error = error
        self.session.add(row)
        self._append(
            rules.ALERT_EVENTS[target],
            rules.EntityType.ALERT,
            alert_id,
            row.run_id,
            {**payload, **_model_dump(_alert_record(row))},
        )
        return _alert_record(row)


class _Reader:
    """Read side with bounded pages and typed projections."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def _require_run(self, run_id: str) -> RunRow:
        row = self.session.get(RunRow, run_id)
        if row is None:
            raise rules.UnknownRunError("run not found")
        return row

    def list_events(
        self,
        run_id: str,
        cursor: str | None = None,
        limit: int = DEFAULT_LIMIT,
    ) -> s.Page[s.EventRecord]:
        _check_limit(limit)
        self._require_run(run_id)
        after = _parse_cursor(cursor, 0)
        rows = self.session.scalars(
            select(EventRow)
            .where(EventRow.run_id == run_id, EventRow.sequence > after)
            .order_by(EventRow.sequence)
            .limit(limit)
        ).all()
        items = [_event_record(row) for row in rows]
        return s.Page(
            items=items,
            next_cursor=str(items[-1].sequence) if len(rows) == limit else None,
        )

    def replay_from_sequence(
        self, sequence: int, limit: int = DEFAULT_LIMIT
    ) -> s.Page[s.EventRecord]:
        _check_limit(limit)
        if sequence < 1:
            raise ValueError("sequence must be positive")
        rows = self.session.scalars(
            select(EventRow)
            .where(EventRow.sequence >= sequence)
            .order_by(EventRow.sequence)
            .limit(limit)
        ).all()
        if not rows:
            return s.Page(items=[], next_cursor=None)
        if rows[0].sequence != sequence:
            raise rules.SequenceGapError(
                f"event sequence gap before {sequence}, found {rows[0].sequence}"
            )
        previous = rows[0].sequence
        for row in rows[1:]:
            if row.sequence != previous + 1:
                raise rules.SequenceGapError(
                    f"event sequence gap between {previous} and {row.sequence}"
                )
            previous = row.sequence
        items = [_event_record(row) for row in rows]
        return s.Page(
            items=items,
            next_cursor=str(items[-1].sequence) if len(rows) == limit else None,
        )

    def open_positions(
        self,
        run_id: str,
        cursor: str | None = None,
        limit: int = DEFAULT_LIMIT,
    ) -> s.Page[s.PositionRecord]:
        _check_limit(limit)
        self._require_run(run_id)
        after = _parse_cursor(cursor, 0)
        pairs = self.session.execute(
            select(PositionRow, EventRow.sequence)
            .join(EventRow, EventRow.event_id == PositionRow.open_event_id)
            .where(
                PositionRow.run_id == run_id,
                PositionRow.status == rules.PositionStatus.OPEN.value,
                EventRow.sequence > after,
            )
            .order_by(EventRow.sequence)
            .limit(limit)
        ).all()
        items = [_position_record(row) for row, _ in pairs]
        return s.Page(
            items=items,
            next_cursor=str(pairs[-1][1]) if len(pairs) == limit else None,
        )

    def recent_decisions(
        self,
        run_id: str,
        cursor: str | None = None,
        limit: int = DEFAULT_LIMIT,
    ) -> s.Page[s.DecisionRecord]:
        _check_limit(limit)
        self._require_run(run_id)
        before = _parse_cursor(cursor, 2**31 - 1)
        pairs = self.session.execute(
            select(DecisionRow, EventRow.sequence)
            .join(EventRow, EventRow.event_id == DecisionRow.event_id)
            .where(
                DecisionRow.run_id == run_id,
                EventRow.sequence < before,
            )
            .order_by(EventRow.sequence.desc())
            .limit(limit)
        ).all()
        items = [_decision_record(row) for row, _ in pairs]
        return s.Page(
            items=items,
            next_cursor=str(pairs[-1][1]) if len(pairs) == limit else None,
        )

    def alerts(
        self,
        run_id: str,
        cursor: str | None = None,
        limit: int = DEFAULT_LIMIT,
    ) -> s.Page[s.AlertRecord]:
        _check_limit(limit)
        self._require_run(run_id)
        before = _parse_cursor(cursor, 2**31 - 1)
        pairs = self.session.execute(
            select(AlertRow, EventRow.sequence)
            .join(EventRow, EventRow.event_id == AlertRow.event_id)
            .where(AlertRow.run_id == run_id, EventRow.sequence < before)
            .order_by(EventRow.sequence.desc())
            .limit(limit)
        ).all()
        items = [_alert_record(row) for row, _ in pairs]
        return s.Page(
            items=items,
            next_cursor=str(pairs[-1][1]) if len(pairs) == limit else None,
        )

    def run_summary(self, run_id: str) -> s.RunSummary:
        run = self._require_run(run_id)
        counts = dict(
            self.session.execute(
                select(DecisionRow.action, func.count())
                .where(DecisionRow.run_id == run_id)
                .group_by(DecisionRow.action)
            ).all()
        )
        trade_count = self.session.scalar(
            select(func.count())
            .select_from(TradeRow)
            .join(OrderRow, OrderRow.order_id == TradeRow.order_id)
            .join(DecisionRow, DecisionRow.decision_id == OrderRow.decision_id)
            .where(DecisionRow.run_id == run_id)
        )
        pnl_values = self.session.scalars(
            select(PositionRow.pnl).where(
                PositionRow.run_id == run_id,
                PositionRow.pnl.is_not(None),
            )
        ).all()
        realized = sum((value for value in pnl_values if value is not None), Decimal("0"))
        return s.RunSummary(
            run_id=run.run_id,
            mode=rules.TradingMode(run.mode),
            status=rules.RunStatus(run.status),
            started_at=run.started_at,
            stopped_at=run.stopped_at,
            decision_count=int(counts.get(rules.DecisionAction.TRADE.value, 0))
            + int(counts.get(rules.DecisionAction.SKIP.value, 0)),
            skip_count=int(counts.get(rules.DecisionAction.SKIP.value, 0)),
            trade_count=int(trade_count or 0),
            realized_pnl=realized,
        )

    def run_context(self, run_id: str) -> tuple[rules.TradingMode, str]:
        run = self._require_run(run_id)
        config = self.session.get(ConfigVersionRow, run.config_version_id)
        if config is None:
            raise rules.UnknownRunError("config version not found")
        return rules.TradingMode(run.mode), config.caps_json

    def _run_id_for_decision(self, decision_id: str) -> str:
        decision = self.session.get(DecisionRow, decision_id)
        if decision is None:
            raise rules.UnknownRunError("decision not found")
        return decision.run_id

    def order_context(self, order_id: str) -> tuple[str, rules.TradingMode]:
        order = self.session.get(OrderRow, order_id)
        if order is None:
            raise rules.DuplicateRecordError("order not found")
        run_id = self._run_id_for_decision(order.decision_id)
        return run_id, rules.TradingMode(order.mode)

    def position_for_close(self, position_id: str) -> tuple[Decimal, Decimal, Decimal]:
        result = self.session.execute(
            select(PositionRow.entry_price, PositionRow.amount, TradeRow.fee)
            .join(TradeRow, TradeRow.trade_id == PositionRow.trade_id)
            .where(PositionRow.position_id == position_id)
        ).one_or_none()
        if result is None:
            raise rules.DuplicateRecordError("position not found")
        return result[0], result[1], result[2]


class SqlAlchemyDataModelStore:
    """Store factory that binds the ports to one SQLite engine."""

    def __init__(self, database_url: str) -> None:
        self.engine = create_engine(
            database_url,
            connect_args={"check_same_thread": False, "timeout": 30},
        )
        self._sessions = sessionmaker(bind=self.engine, expire_on_commit=False)

    def create_schema(self) -> None:
        """Create tables directly for tests that do not run Alembic."""
        Base.metadata.create_all(self.engine)

    @contextmanager
    def write(self) -> Iterator[_Writer]:
        """Yield a writer and commit once all appends and transitions finish."""
        with self._sessions() as session:
            writer = _Writer(session)
            try:
                yield writer
                for attempt in range(MAX_WRITES):
                    try:
                        session.commit()
                        break
                    except OperationalError as error:
                        if not _is_busy(error) or attempt == MAX_WRITES - 1:
                            raise
                        session.rollback()
                        time.sleep(random.uniform(0.01, 0.05) * (attempt + 1))
            except Exception:
                session.rollback()
                raise

    @contextmanager
    def read(self) -> Iterator[_Reader]:
        """Yield a reader over a short lived session."""
        with self._sessions() as session:
            yield _Reader(session)
