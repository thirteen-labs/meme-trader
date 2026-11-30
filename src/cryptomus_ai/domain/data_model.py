"""Pure domain rules for the append only data model."""

import hashlib
import json
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

MAX_DECIMAL_PLACES = 18
DECIMAL_QUANTUM = Decimal("0.000000000000000001")
DEFAULT_PAGE_LIMIT = 100
MAX_PAGE_LIMIT = 500
REDACTED_VALUE = "***REDACTED***"
REDACTED_KEYS = frozenset(
    {
        "access_token",
        "api_key",
        "authorization",
        "bot_token",
        "mnemonic",
        "password",
        "private_key",
        "refresh_token",
        "secret",
        "secret_key",
        "token",
    }
)
APPROVAL_REF_PATTERN = re.compile(r"^keyring:[^:\s]+:[^:\s]+$")
SECRET_TEXT_PATTERNS = (
    re.compile(r"Bearer\s+\S+", re.IGNORECASE),
    re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"),
    re.compile(
        r"(?i)\b(private[_-]?key|bot[_-]?token|access[_-]?token|refresh[_-]?token"
        r"|secret[_-]?key|api[_-]?key|mnemonic|token|secret|password)"
        r"([\"']?\s*[:=]\s*[\"']?)([^\s,\"'}]+)"
    ),
)


class DataModelError(Exception):
    """Base error for the data model."""


class InvalidTransitionError(DataModelError):
    """Raised when a state transition is not allowed."""


class DuplicateRecordError(DataModelError):
    """Raised when a unique record already exists."""


class SequenceGapError(DataModelError):
    """Raised when replay finds a missing event sequence."""


class MigrationError(DataModelError):
    """Raised when migration state is unsafe."""


class UnknownRunError(DataModelError):
    """Raised when a run id does not exist."""


class TradingMode(StrEnum):
    PAPER = "paper"
    LIVE = "live"


class EntityType(StrEnum):
    RUN = "run"
    CONFIG_VERSION = "config_version"
    CANDIDATE = "candidate"
    SCORE = "score"
    DECISION = "decision"
    ORDER = "order"
    TRADE = "trade"
    POSITION = "position"
    ALERT = "alert"


class EventType(StrEnum):
    RUN_STARTED = "run_started"
    RUN_STOPPED = "run_stopped"
    RUN_FAILED = "run_failed"
    CONFIG_VERSION_CREATED = "config_version_created"
    CANDIDATE_FOUND = "candidate_found"
    SCORE_CREATED = "score_created"
    DECISION_MADE = "decision_made"
    ORDER_PENDING = "order_pending"
    ORDER_PLACED = "order_placed"
    ORDER_FILLED = "order_filled"
    ORDER_REJECTED = "order_rejected"
    ORDER_CANCELLED = "order_cancelled"
    POSITION_OPENED = "position_opened"
    POSITION_CLOSED = "position_closed"
    POSITION_STOPPED_OUT = "position_stopped_out"
    ALERT_QUEUED = "alert_queued"
    ALERT_SENT = "alert_sent"
    ALERT_FAILED = "alert_failed"
    DUPLICATE_IGNORED = "duplicate_ignored"


class RunStatus(StrEnum):
    STARTING = "starting"
    RUNNING = "running"
    STOPPED = "stopped"
    FAILED = "failed"


class OrderStatus(StrEnum):
    PENDING = "pending"
    PLACED = "placed"
    FILLED = "filled"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class OrderSide(StrEnum):
    BUY = "buy"
    SELL = "sell"


class Chain(StrEnum):
    SOLANA = "solana"


class FeeAsset(StrEnum):
    SOL = "SOL"


class AlertChannel(StrEnum):
    TELEGRAM = "telegram"


class PositionStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    STOPPED_OUT = "stopped out"


class AlertStatus(StrEnum):
    QUEUED = "queued"
    SENT = "sent"
    FAILED = "failed"


class DecisionAction(StrEnum):
    TRADE = "trade"
    SKIP = "skip"


class DecisionReason(StrEnum):
    ACCEPTED = "accepted"
    PROVIDER_ERROR = "provider_error"
    SCORE_BELOW_THRESHOLD = "score_below_threshold"
    CAPS_EXCEEDED = "caps_exceeded"
    KILL_SWITCH = "kill_switch"
    STALE_CANDIDATE = "stale_candidate"
    DUPLICATE_DETECTED = "duplicate_detected"
    MANUAL_STOP = "manual_stop"


class ScoreVerdict(StrEnum):
    TRADE = "trade"
    WATCH = "watch"
    SKIP = "skip"


SKIP_REASONS = frozenset(
    reason for reason in DecisionReason if reason is not DecisionReason.ACCEPTED
)
RULE_REASONS = frozenset(
    {
        DecisionReason.CAPS_EXCEEDED,
        DecisionReason.KILL_SWITCH,
        DecisionReason.STALE_CANDIDATE,
        DecisionReason.DUPLICATE_DETECTED,
        DecisionReason.MANUAL_STOP,
    }
)

RUN_TRANSITIONS: dict[RunStatus, frozenset[RunStatus]] = {
    RunStatus.STARTING: frozenset({RunStatus.RUNNING}),
    RunStatus.RUNNING: frozenset({RunStatus.STOPPED, RunStatus.FAILED}),
    RunStatus.STOPPED: frozenset(),
    RunStatus.FAILED: frozenset(),
}
RUN_EVENTS: dict[RunStatus, EventType] = {
    RunStatus.RUNNING: EventType.RUN_STARTED,
    RunStatus.STOPPED: EventType.RUN_STOPPED,
    RunStatus.FAILED: EventType.RUN_FAILED,
}

ORDER_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.PENDING: frozenset({OrderStatus.PLACED}),
    OrderStatus.PLACED: frozenset(
        {OrderStatus.FILLED, OrderStatus.REJECTED, OrderStatus.CANCELLED}
    ),
    OrderStatus.FILLED: frozenset(),
    OrderStatus.REJECTED: frozenset(),
    OrderStatus.CANCELLED: frozenset(),
}
ORDER_EVENTS: dict[OrderStatus, EventType] = {
    OrderStatus.PLACED: EventType.ORDER_PLACED,
    OrderStatus.FILLED: EventType.ORDER_FILLED,
    OrderStatus.REJECTED: EventType.ORDER_REJECTED,
    OrderStatus.CANCELLED: EventType.ORDER_CANCELLED,
}

POSITION_TRANSITIONS: dict[PositionStatus, frozenset[PositionStatus]] = {
    PositionStatus.OPEN: frozenset({PositionStatus.CLOSED, PositionStatus.STOPPED_OUT}),
    PositionStatus.CLOSED: frozenset(),
    PositionStatus.STOPPED_OUT: frozenset(),
}
POSITION_EVENTS: dict[PositionStatus, EventType] = {
    PositionStatus.CLOSED: EventType.POSITION_CLOSED,
    PositionStatus.STOPPED_OUT: EventType.POSITION_STOPPED_OUT,
}

ALERT_TRANSITIONS: dict[AlertStatus, frozenset[AlertStatus]] = {
    AlertStatus.QUEUED: frozenset({AlertStatus.SENT, AlertStatus.FAILED}),
    AlertStatus.SENT: frozenset(),
    AlertStatus.FAILED: frozenset(),
}
ALERT_EVENTS: dict[AlertStatus, EventType] = {
    AlertStatus.SENT: EventType.ALERT_SENT,
    AlertStatus.FAILED: EventType.ALERT_FAILED,
}


def new_id() -> str:
    """Return a new UUID4 text id."""
    return str(uuid4())


def ensure_uuid4(value: str) -> str:
    """Validate a UUID4 text id."""
    parsed = UUID(value)
    if parsed.version != 4:
        raise ValueError("id must be UUID4")
    return str(parsed)


def utc_now() -> datetime:
    """Return the current time in UTC."""
    return datetime.now(UTC)


def ensure_utc(value: datetime) -> datetime:
    """Require a timezone aware timestamp and convert it to UTC."""
    if value.tzinfo is None:
        raise ValueError("timestamp must include a timezone")
    return value.astimezone(UTC)


def format_utc(value: datetime) -> str:
    """Render a UTC timestamp as ISO 8601 text."""
    return ensure_utc(value).isoformat().replace("+00:00", "Z")


def parse_utc(value: str) -> datetime:
    """Parse stored ISO 8601 text into a UTC timestamp."""
    return ensure_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))


def validate_decimal(value: Decimal) -> Decimal:
    """Validate a finite Decimal with no more than 18 decimal places."""
    if not value.is_finite():
        raise ValueError("decimal must be finite")
    exponent = value.as_tuple().exponent
    if not isinstance(exponent, int) or exponent < -MAX_DECIMAL_PLACES:
        raise ValueError("decimal has too many decimal places")
    return value


def format_decimal(value: Decimal) -> str:
    """Render a validated Decimal without exponent notation."""
    return format(validate_decimal(value), "f")


def ensure_unit_interval(value: Decimal) -> Decimal:
    """Require a Decimal between zero and one."""
    validated = validate_decimal(value)
    if not Decimal("0") <= validated <= Decimal("1"):
        raise ValueError("value must be between zero and one")
    return validated


def ensure_approval_ref(value: str) -> str:
    """Validate a keyring reference with no secret value inside it."""
    if not APPROVAL_REF_PATTERN.fullmatch(value):
        raise ValueError("approval reference must use keyring format")
    return value


def redact_secrets(value: Any) -> Any:
    """Recursively redact secret keys and secret looking fragments in text."""
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for raw_key, item in value.items():
            key = str(raw_key)
            if key.lower() in REDACTED_KEYS:
                result[key] = REDACTED_VALUE
            else:
                result[key] = redact_secrets(item)
        return result
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_secrets(item) for item in value)
    if isinstance(value, str):
        return redact_text(value)
    return value


def redact_text(value: str) -> str:
    """Replace secret looking fragments in free form adapter error text."""
    result = value
    result = SECRET_TEXT_PATTERNS[0].sub("Bearer " + REDACTED_VALUE, result)
    result = SECRET_TEXT_PATTERNS[1].sub(REDACTED_VALUE, result)
    result = SECRET_TEXT_PATTERNS[2].sub(
        lambda match: f"{match.group(1)}{match.group(2)}{REDACTED_VALUE}", result
    )
    return result


def canonical_json(value: Any) -> str:
    """Serialize a value with sorted keys and stable scalar forms."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=_json_default,
    )


def _json_default(value: Any) -> str:
    if isinstance(value, Decimal):
        return format_decimal(value)
    if isinstance(value, datetime):
        return format_utc(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, StrEnum):
        return value.value
    raise TypeError(f"unsupported JSON value: {type(value)!r}")


def sha256_text(value: str) -> str:
    """Return the SHA-256 hex digest of a text value."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def hash_object(value: Any) -> str:
    """Return the SHA-256 digest of canonical redacted JSON."""
    return sha256_text(canonical_json(redact_secrets(value)))


def candidate_key(
    source: str,
    pool_address: str,
    token_mint: str,
    discovered_at: datetime,
) -> str:
    """Return the dedupe key for a candidate in a 60 second bucket."""
    moment = ensure_utc(discovered_at)
    bucket_seconds = int(moment.timestamp()) // 60 * 60
    bucket = datetime.fromtimestamp(bucket_seconds, tz=UTC)
    return hash_object(
        {
            "source": source,
            "pool_address": pool_address,
            "token_mint": token_mint,
            "discovered_bucket": format_utc(bucket),
        }
    )


def input_hash(candidate_id: str, prompt_input: str) -> str:
    """Return the scoring input hash for a candidate and prompt input."""
    return hash_object({"candidate_id": candidate_id, "prompt_input": prompt_input})


def order_idempotency_key(decision_id: str, quote_id: str, amount_in: Decimal) -> str:
    """Return the order dedupe key from a decision, quote, and amount."""
    return hash_object(
        {
            "decision_id": decision_id,
            "quote_id": quote_id,
            "amount_in": format_decimal(amount_in),
        }
    )


def empty_caps() -> dict[str, Any]:
    """Return the versioned empty caps snapshot used before risk rules land."""
    return {"schema_version": 1, "values": {}}


def ensure_transition(
    current: Any,
    target: Any,
    transitions: Mapping[Any, frozenset[Any]],
) -> None:
    """Require a transition that the state machine allows."""
    allowed = transitions.get(current, frozenset())
    if target not in allowed:
        raise InvalidTransitionError(f"transition from {current} to {target} is not allowed")


def calculate_price(amount_out: Decimal, amount_in: Decimal) -> Decimal:
    """Calculate a fill price to 18 decimal places."""
    validate_decimal(amount_out)
    validate_decimal(amount_in)
    if amount_in <= Decimal("0"):
        raise ValueError("amount in must be positive")
    try:
        return (amount_out / amount_in).quantize(DECIMAL_QUANTUM)
    except InvalidOperation as error:
        raise ValueError("price calculation failed") from error


def calculate_pnl(
    entry_price: Decimal,
    exit_price: Decimal,
    amount: Decimal,
    fee: Decimal,
) -> Decimal:
    """Calculate realized pnl in quote asset units including converted fees."""
    for value in (entry_price, exit_price, amount, fee):
        validate_decimal(value)
    result = ((exit_price - entry_price) * amount) - (fee * exit_price)
    try:
        return result.quantize(DECIMAL_QUANTUM)
    except InvalidOperation as error:
        raise ValueError("pnl calculation failed") from error
