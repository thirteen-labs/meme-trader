"""Pydantic boundary schemas for the append only data model."""

from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, PlainSerializer, model_validator

from cryptomus_ai.domain import data_model as rules


def _parse_decimal(value: Any) -> Decimal:
    if isinstance(value, bool) or isinstance(value, float):
        raise ValueError("decimal values must be text, integers, or Decimal")
    try:
        if isinstance(value, Decimal):
            return rules.validate_decimal(value)
        if isinstance(value, int):
            return rules.validate_decimal(Decimal(value))
        if isinstance(value, str):
            return rules.validate_decimal(Decimal(value))
    except InvalidOperation as error:
        raise ValueError("invalid decimal value") from error
    raise ValueError("invalid decimal value")


DecimalValue = Annotated[
    Decimal,
    BeforeValidator(_parse_decimal),
    PlainSerializer(rules.format_decimal, return_type=str),
]


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        return rules.ensure_utc(value)
    if isinstance(value, str):
        return rules.parse_utc(value)
    raise ValueError("timestamp must be text or datetime")


UtcTimestamp = Annotated[
    datetime,
    BeforeValidator(_parse_timestamp),
    PlainSerializer(rules.format_utc, return_type=str),
]


def _parse_id(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("id must be text")
    return rules.ensure_uuid4(value)


def _redact_text(value: Any) -> Any:
    if isinstance(value, str):
        return rules.redact_text(value)
    return value


RecordId = Annotated[str, BeforeValidator(_parse_id)]
RedactedText = Annotated[str, BeforeValidator(_redact_text)]
OptionalRedactedText = Annotated[str | None, BeforeValidator(_redact_text)]


class BoundaryModel(BaseModel):
    """Base for all validated records crossing into storage."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Page[T](BoundaryModel):
    """One bounded page of typed read results."""

    items: list[T]
    next_cursor: str | None = None


class EventEnvelope(BoundaryModel):
    """An append only event with a full redacted payload."""

    event_type: rules.EventType
    entity_type: rules.EntityType
    entity_id: RecordId
    run_id: RecordId
    occurred_at: UtcTimestamp
    payload: dict[str, Any]
    idempotency_key: str | None = None

    @model_validator(mode="before")
    @classmethod
    def redact_payload(cls, values: Any) -> Any:
        if isinstance(values, dict) and "payload" in values:
            return {**values, "payload": rules.redact_secrets(values["payload"])}
        return values


class EventRecord(EventEnvelope):
    """A stored event with its sequence and digest."""

    event_id: RecordId
    event_key: str
    sequence: int
    payload_hash: str


class RunConfig(BoundaryModel):
    """Validated settings needed to start a run."""

    mode: rules.TradingMode
    config_hash: str
    caps_json: str
    app_version: str


class RunRecord(BoundaryModel):
    """Current state of one bot run."""

    run_id: RecordId
    mode: rules.TradingMode
    started_at: UtcTimestamp
    status: rules.RunStatus
    app_version: str
    config_version_id: RecordId
    stopped_at: UtcTimestamp | None = None


class ConfigVersionRecord(BoundaryModel):
    """A hashed configuration snapshot with reference only approval."""

    config_version_id: RecordId
    config_hash: str
    mode: rules.TradingMode
    caps_json: str
    created_at: UtcTimestamp
    approved_at: UtcTimestamp | None = None
    approval_ref: str | None = None


class CandidateInput(BoundaryModel):
    """Validated feed fields for a discovered candidate."""

    token_mint: str
    symbol: str
    chain: rules.Chain
    source: str
    pool_address: str
    discovered_at: UtcTimestamp
    price: DecimalValue
    liquidity: DecimalValue
    volume_24h: DecimalValue
    age_seconds: int
    raw_payload: RedactedText


class CandidateRecord(CandidateInput):
    """A stored candidate and its append identity."""

    candidate_id: RecordId
    run_id: RecordId
    event_id: RecordId
    candidate_key: str


class ScoreInput(BoundaryModel):
    """Validated scoring adapter output."""

    candidate_id: RecordId
    model: str
    prompt_version: str
    input_hash: str
    score: DecimalValue
    confidence: DecimalValue
    verdict: rules.ScoreVerdict
    explanation: RedactedText
    cost_usd: DecimalValue
    latency_ms: int
    raw_response: RedactedText


class ScoreRecord(ScoreInput):
    """A stored score and its append identity."""

    score_id: RecordId
    event_id: RecordId


class QuoteInput(BoundaryModel):
    """A validated execution quote attached to a trade decision."""

    quote_id: str
    side: rules.OrderSide
    amount_in: DecimalValue
    expected_amount_out: DecimalValue


class DecisionInput(BoundaryModel):
    """A decision computed by the application layer."""

    run_id: RecordId
    candidate_id: RecordId
    action: rules.DecisionAction
    reason: rules.DecisionReason
    caps_snapshot: str
    score_id: RecordId | None = None
    provider_name: str | None = None
    provider_error: OptionalRedactedText = None
    quote: QuoteInput | None = None


class DecisionRecord(BoundaryModel):
    """A stored decision."""

    decision_id: RecordId
    run_id: RecordId
    candidate_id: RecordId
    event_id: RecordId
    action: rules.DecisionAction
    reason: rules.DecisionReason
    caps_snapshot: str
    score_id: RecordId | None = None
    provider_name: str | None = None
    provider_error: OptionalRedactedText = None


class OrderRecord(BoundaryModel):
    """A pending or placed order with scheduler intent fields."""

    order_id: RecordId
    decision_id: RecordId
    event_id: RecordId
    quote_id: str
    idempotency_key: str
    mode: rules.TradingMode
    side: rules.OrderSide
    amount_in: DecimalValue
    expected_amount_out: DecimalValue
    status: rules.OrderStatus
    attempt_count: int
    next_retry_at: UtcTimestamp | None = None
    placed_at: UtcTimestamp | None = None
    provider_reference: str | None = None
    claim_owner: str | None = None
    last_error: OptionalRedactedText = None
    duplicate_of_order_id: RecordId | None = None


class FillInput(BoundaryModel):
    """A validated provider fill or deterministic paper fill."""

    order_id: RecordId
    signature: str | None = None
    filled_amount_in: DecimalValue
    filled_amount_out: DecimalValue
    fee: DecimalValue
    fee_asset: rules.FeeAsset
    filled_at: UtcTimestamp


class TradeRecord(BoundaryModel):
    """A stored fill with exact decimal text."""

    trade_id: RecordId
    order_id: RecordId
    event_id: RecordId
    signature: str
    filled_amount_in: DecimalValue
    filled_amount_out: DecimalValue
    price: DecimalValue
    fee: DecimalValue
    fee_asset: rules.FeeAsset
    filled_at: UtcTimestamp
    duplicate_of_trade_id: RecordId | None = None


class PositionRecord(BoundaryModel):
    """A stored position with declared mutable close fields."""

    position_id: RecordId
    run_id: RecordId
    trade_id: RecordId
    open_event_id: RecordId
    token_mint: str
    amount: DecimalValue
    entry_price: DecimalValue
    status: rules.PositionStatus
    close_event_id: RecordId | None = None
    exit_price: DecimalValue | None = None
    stop_loss: DecimalValue | None = None
    take_profit: DecimalValue | None = None
    pnl: DecimalValue | None = None
    closed_at: UtcTimestamp | None = None


class AlertInput(BoundaryModel):
    """A validated alert queued for an operator."""

    run_id: RecordId
    event_type: rules.EventType
    channel: rules.AlertChannel
    recipient_ref: str
    created_at: UtcTimestamp


class AlertRecord(BoundaryModel):
    """A stored alert with delivery state."""

    alert_id: RecordId
    run_id: RecordId
    event_id: RecordId
    event_type: rules.EventType
    channel: rules.AlertChannel
    recipient_ref: str
    status: rules.AlertStatus
    created_at: UtcTimestamp
    sent_at: UtcTimestamp | None = None
    error: OptionalRedactedText = None


class RunSummary(BoundaryModel):
    """Typed dashboard summary with realized pnl only."""

    run_id: RecordId
    mode: rules.TradingMode
    status: rules.RunStatus
    started_at: UtcTimestamp
    stopped_at: UtcTimestamp | None = None
    decision_count: int
    skip_count: int
    trade_count: int
    realized_pnl: DecimalValue
