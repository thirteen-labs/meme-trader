"""SQLAlchemy models for the append only data model."""

from decimal import Decimal
from typing import Any

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from cryptomus_ai.domain import data_model as rules


class DecimalText(TypeDecorator[Decimal]):
    """Store validated Decimal values as exact text with no float conversion."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Decimal | None, dialect: Dialect) -> str | None:
        if value is None:
            return None
        return rules.format_decimal(value)

    def process_result_value(self, value: str | None, dialect: Dialect) -> Decimal | None:
        if value is None:
            return None
        return rules.validate_decimal(Decimal(value))


class Base(DeclarativeBase):
    """Declarative base for every table in the data model."""


class EventRow(Base):
    """Append only evidence with a global sequence and full redacted payload."""

    __tablename__ = "events"
    __table_args__ = (
        UniqueConstraint("sequence", name="uq_events_sequence"),
        UniqueConstraint("event_key", name="uq_events_event_key"),
        UniqueConstraint("idempotency_key", name="uq_events_idempotency_key"),
    )

    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    event_key: Mapped[str] = mapped_column(String(36), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id"), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    occurred_at: Mapped[str] = mapped_column(String(32), nullable=False)
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)


class RunRow(Base):
    """Current state of a run and its configuration version link."""

    __tablename__ = "runs"

    run_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    mode: Mapped[str] = mapped_column(String(8), nullable=False)
    started_at: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    app_version: Mapped[str] = mapped_column(String(64), nullable=False)
    config_version_id: Mapped[str] = mapped_column(
        ForeignKey("config_versions.config_version_id"), nullable=False
    )
    stopped_at: Mapped[str | None] = mapped_column(String(32), nullable=True)


class ConfigVersionRow(Base):
    """A hashed settings snapshot with reference only live approval."""

    __tablename__ = "config_versions"
    __table_args__ = (UniqueConstraint("config_hash", name="uq_config_versions_hash"),)

    config_version_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    mode: Mapped[str] = mapped_column(String(8), nullable=False)
    caps_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    approved_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    approval_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)


class CandidateRow(Base):
    """A discovered candidate with feed evidence and dedupe key."""

    __tablename__ = "candidates"
    __table_args__ = (UniqueConstraint("candidate_key", name="uq_candidates_key"),)

    candidate_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id"), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.event_id"), nullable=False)
    candidate_key: Mapped[str] = mapped_column(String(64), nullable=False)
    token_mint: Mapped[str] = mapped_column(String(64), nullable=False)
    symbol: Mapped[str] = mapped_column(String(64), nullable=False)
    chain: Mapped[str] = mapped_column(String(16), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    pool_address: Mapped[str] = mapped_column(String(64), nullable=False)
    discovered_at: Mapped[str] = mapped_column(String(32), nullable=False)
    price: Mapped[Decimal] = mapped_column(DecimalText, nullable=False)
    liquidity: Mapped[Decimal] = mapped_column(DecimalText, nullable=False)
    volume_24h: Mapped[Decimal] = mapped_column(DecimalText, nullable=False)
    age_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_payload: Mapped[str] = mapped_column(Text, nullable=False)


class ScoreRow(Base):
    """AI scoring output with exact decimal text and redacted raw response."""

    __tablename__ = "scores"

    score_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    candidate_id: Mapped[str] = mapped_column(
        ForeignKey("candidates.candidate_id"), nullable=False, index=True
    )
    event_id: Mapped[str] = mapped_column(ForeignKey("events.event_id"), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    score: Mapped[Decimal] = mapped_column(DecimalText, nullable=False)
    confidence: Mapped[Decimal] = mapped_column(DecimalText, nullable=False)
    verdict: Mapped[str] = mapped_column(String(16), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    cost_usd: Mapped[Decimal] = mapped_column(DecimalText, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_response: Mapped[str] = mapped_column(Text, nullable=False)


class DecisionRow(Base):
    """A trade or skip decision with a verbatim caps snapshot."""

    __tablename__ = "decisions"

    decision_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id"), nullable=False, index=True)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("candidates.candidate_id"), nullable=False)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.event_id"), nullable=False)
    score_id: Mapped[str | None] = mapped_column(ForeignKey("scores.score_id"), nullable=True)
    action: Mapped[str] = mapped_column(String(8), nullable=False)
    reason: Mapped[str] = mapped_column(String(32), nullable=False)
    caps_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    provider_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    provider_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class OrderRow(Base):
    """An order with pending intent fields for crash recovery."""

    __tablename__ = "orders"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_orders_idempotency"),)

    order_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    decision_id: Mapped[str] = mapped_column(ForeignKey("decisions.decision_id"), nullable=False)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.event_id"), nullable=False)
    quote_id: Mapped[str] = mapped_column(String(128), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    mode: Mapped[str] = mapped_column(String(8), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    amount_in: Mapped[Decimal] = mapped_column(DecimalText, nullable=False)
    expected_amount_out: Mapped[Decimal] = mapped_column(DecimalText, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_retry_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    placed_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    provider_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    claim_owner: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    duplicate_of_order_id: Mapped[str | None] = mapped_column(
        ForeignKey("orders.order_id"), nullable=True
    )


class TradeRow(Base):
    """A fill with a unique signature and exact decimal text."""

    __tablename__ = "trades"
    __table_args__ = (UniqueConstraint("signature", name="uq_trades_signature"),)

    trade_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.order_id"), nullable=False)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.event_id"), nullable=False)
    signature: Mapped[str] = mapped_column(String(256), nullable=False)
    filled_amount_in: Mapped[Decimal] = mapped_column(DecimalText, nullable=False)
    filled_amount_out: Mapped[Decimal] = mapped_column(DecimalText, nullable=False)
    price: Mapped[Decimal] = mapped_column(DecimalText, nullable=False)
    fee: Mapped[Decimal] = mapped_column(DecimalText, nullable=False)
    fee_asset: Mapped[str] = mapped_column(String(32), nullable=False)
    filled_at: Mapped[str] = mapped_column(String(32), nullable=False)
    duplicate_of_trade_id: Mapped[str | None] = mapped_column(
        ForeignKey("trades.trade_id"), nullable=True
    )


class PositionRow(Base):
    """A position with declared close fields and realized pnl."""

    __tablename__ = "positions"
    __table_args__ = (UniqueConstraint("trade_id", name="uq_positions_trade"),)

    position_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id"), nullable=False, index=True)
    trade_id: Mapped[str] = mapped_column(ForeignKey("trades.trade_id"), nullable=False)
    open_event_id: Mapped[str] = mapped_column(ForeignKey("events.event_id"), nullable=False)
    token_mint: Mapped[str] = mapped_column(String(64), nullable=False)
    amount: Mapped[Decimal] = mapped_column(DecimalText, nullable=False)
    entry_price: Mapped[Decimal] = mapped_column(DecimalText, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    close_event_id: Mapped[str | None] = mapped_column(ForeignKey("events.event_id"), nullable=True)
    exit_price: Mapped[Decimal | None] = mapped_column(DecimalText, nullable=True)
    stop_loss: Mapped[Decimal | None] = mapped_column(DecimalText, nullable=True)
    take_profit: Mapped[Decimal | None] = mapped_column(DecimalText, nullable=True)
    pnl: Mapped[Decimal | None] = mapped_column(DecimalText, nullable=True)
    closed_at: Mapped[str | None] = mapped_column(String(32), nullable=True)


class AlertRow(Base):
    """An operator alert with delivery state and redacted error text."""

    __tablename__ = "alerts"

    alert_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.run_id"), nullable=False, index=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.event_id"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    recipient_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    sent_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


ROW_TYPES: dict[str, type[Any]] = {
    "config_version": ConfigVersionRow,
    "run": RunRow,
    "candidate": CandidateRow,
    "score": ScoreRow,
    "decision": DecisionRow,
    "order": OrderRow,
    "trade": TradeRow,
    "position": PositionRow,
    "alert": AlertRow,
}
