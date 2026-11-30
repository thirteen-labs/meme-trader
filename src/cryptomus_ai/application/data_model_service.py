"""Use cases that turn validated inputs into append only records."""

from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any

from cryptomus_ai.application import schemas as s
from cryptomus_ai.application.ports import DataModelStore
from cryptomus_ai.domain import data_model as rules

SECRET_CONFIG_KEYS = frozenset(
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


def config_hash(values: Mapping[str, Any]) -> str:
    """Hash validated settings while excluding every secret key."""
    safe = {
        str(key): str(value)
        for key, value in values.items()
        if str(key).lower() not in SECRET_CONFIG_KEYS
    }
    return rules.hash_object(safe)


def build_run_config(values: Mapping[str, Any], app_version: str) -> s.RunConfig:
    """Build a run config from validated settings with an empty caps snapshot."""
    mode_value = values.get("trading_mode", values.get("mode", rules.TradingMode.PAPER))
    return s.RunConfig(
        mode=rules.TradingMode(str(mode_value)),
        config_hash=config_hash(values),
        caps_json=rules.canonical_json(rules.empty_caps()),
        app_version=app_version,
    )


def start_run(
    store: DataModelStore, config: s.RunConfig, now: datetime | None = None
) -> s.RunRecord:
    """Create a config version and run, then append the run started event."""
    moment = now or rules.utc_now()
    run_id = rules.new_id()
    config_record = s.ConfigVersionRecord(
        config_version_id=rules.new_id(),
        config_hash=config.config_hash,
        mode=config.mode,
        caps_json=config.caps_json,
        created_at=moment,
    )
    with store.write() as writer:
        saved_config = writer.add_config_version(config_record, run_id)
        run_record = s.RunRecord(
            run_id=run_id,
            mode=config.mode,
            started_at=moment,
            status=rules.RunStatus.STARTING,
            app_version=config.app_version,
            config_version_id=saved_config.config_version_id,
        )
        writer.add_run(run_record)
        return writer.transition_run(run_id, rules.RunStatus.RUNNING, {})


def approve_live(
    store: DataModelStore,
    config_version_id: str,
    approval_ref: str,
    now: datetime | None = None,
) -> s.ConfigVersionRecord:
    """Store the keyring reference for operator approval."""
    rules.ensure_approval_ref(approval_ref)
    with store.write() as writer:
        return writer.approve_config_version(
            config_version_id, now or rules.utc_now(), approval_ref
        )


def record_candidate(
    store: DataModelStore,
    run_id: str,
    candidate: s.CandidateInput,
    now: datetime | None = None,
) -> s.CandidateRecord:
    """Append a candidate and deduplicate on the 60 second feed bucket."""
    record = s.CandidateRecord(
        candidate_id=rules.new_id(),
        run_id=run_id,
        event_id=rules.new_id(),
        candidate_key=rules.candidate_key(
            candidate.source,
            candidate.pool_address,
            candidate.token_mint,
            candidate.discovered_at,
        ),
        **candidate.model_dump(),
    )
    with store.write() as writer:
        return writer.add_candidate(record)


def record_score(store: DataModelStore, score: s.ScoreInput) -> s.ScoreRecord:
    """Append a validated score with its canonical input hash."""
    record = s.ScoreRecord(
        score_id=rules.new_id(),
        event_id=rules.new_id(),
        **score.model_dump(),
    )
    with store.write() as writer:
        return writer.add_score(record)


def record_decision(
    store: DataModelStore,
    decision: s.DecisionInput,
    verdict: rules.ScoreVerdict | None,
    now: datetime | None = None,
) -> tuple[s.DecisionRecord, s.OrderRecord | None]:
    """Append a decision and its pending order only for an accepted trade."""
    if decision.action is rules.DecisionAction.TRADE:
        if decision.reason is not rules.DecisionReason.ACCEPTED:
            raise rules.InvalidTransitionError("trade decisions require accepted reason")
        if verdict is not rules.ScoreVerdict.TRADE:
            raise rules.InvalidTransitionError("trade decisions require a trade verdict")
        if decision.quote is None:
            raise rules.InvalidTransitionError("trade decisions require a quote")
    else:
        if decision.reason not in rules.SKIP_REASONS:
            raise rules.InvalidTransitionError("skip decisions require a reject reason")
        if decision.quote is not None:
            raise rules.InvalidTransitionError("skip decisions cannot carry a quote")
        if decision.reason is rules.DecisionReason.PROVIDER_ERROR and (
            not decision.provider_name or not decision.provider_error
        ):
            raise rules.InvalidTransitionError("provider errors require provider details")

    with store.read() as reader:
        mode, caps_snapshot = reader.run_context(decision.run_id)
    provider_error = (
        rules.redact_text(decision.provider_error) if decision.provider_error is not None else None
    )
    decision_record = s.DecisionRecord(
        decision_id=rules.new_id(),
        run_id=decision.run_id,
        candidate_id=decision.candidate_id,
        event_id=rules.new_id(),
        action=decision.action,
        reason=decision.reason,
        caps_snapshot=caps_snapshot,
        score_id=decision.score_id,
        provider_name=decision.provider_name,
        provider_error=provider_error,
    )
    order_record: s.OrderRecord | None = None
    if decision.quote is not None:
        quote = decision.quote
        order_record = s.OrderRecord(
            order_id=rules.new_id(),
            decision_id=decision_record.decision_id,
            event_id=rules.new_id(),
            quote_id=quote.quote_id,
            idempotency_key=rules.order_idempotency_key(
                decision_record.decision_id, quote.quote_id, quote.amount_in
            ),
            mode=mode,
            side=quote.side,
            amount_in=quote.amount_in,
            expected_amount_out=quote.expected_amount_out,
            status=rules.OrderStatus.PENDING,
            attempt_count=0,
        )
    with store.write() as writer:
        writer.add_decision(decision_record)
        if order_record is not None:
            writer.add_order(order_record)
    return decision_record, order_record


def claim_order(
    store: DataModelStore,
    order_id: str,
    owner: str,
    next_retry_at: datetime,
    last_error: str | None = None,
) -> s.OrderRecord:
    """Claim a pending order for the scheduler with redacted error text."""
    with store.write() as writer:
        return writer.claim_order(
            order_id,
            owner,
            next_retry_at,
            rules.redact_text(last_error) if last_error is not None else None,
        )


def place_order(
    store: DataModelStore,
    order_id: str,
    provider_reference: str,
    now: datetime | None = None,
) -> s.OrderRecord:
    """Record provider acknowledgement of an order."""
    with store.write() as writer:
        return writer.transition_order(
            order_id,
            rules.OrderStatus.PLACED,
            {"provider_reference": provider_reference},
            placed_at=now or rules.utc_now(),
            provider_reference=provider_reference,
        )


def reject_order(
    store: DataModelStore,
    order_id: str,
    error: str | None = None,
) -> s.OrderRecord:
    """Reject an order with redacted provider text and no trade."""
    with store.write() as writer:
        return writer.transition_order(
            order_id,
            rules.OrderStatus.REJECTED,
            {"error": rules.redact_text(error or "")},
            last_error=rules.redact_text(error) if error is not None else None,
        )


def cancel_order(store: DataModelStore, order_id: str) -> s.OrderRecord:
    """Cancel an order with no trade or position."""
    with store.write() as writer:
        return writer.transition_order(order_id, rules.OrderStatus.CANCELLED, {})


def record_fill(
    store: DataModelStore,
    fill: s.FillInput,
    token_mint: str,
    stop_loss: Decimal | None = None,
    take_profit: Decimal | None = None,
) -> tuple[s.TradeRecord, s.PositionRecord]:
    """Append a fill, mark the order filled, and open its position."""
    signature = fill.signature or f"paper:{fill.order_id}"
    price = rules.calculate_price(fill.filled_amount_out, fill.filled_amount_in)
    trade_record = s.TradeRecord(
        trade_id=rules.new_id(),
        order_id=fill.order_id,
        event_id=rules.new_id(),
        signature=signature,
        filled_amount_in=fill.filled_amount_in,
        filled_amount_out=fill.filled_amount_out,
        price=price,
        fee=fill.fee,
        fee_asset=fill.fee_asset,
        filled_at=fill.filled_at,
    )
    with store.read() as reader:
        run_id, _ = reader.order_context(fill.order_id)
    position_record = s.PositionRecord(
        position_id=rules.new_id(),
        run_id=run_id,
        trade_id=trade_record.trade_id,
        open_event_id=rules.new_id(),
        token_mint=token_mint,
        amount=fill.filled_amount_in,
        entry_price=price,
        status=rules.PositionStatus.OPEN,
    )
    with store.write() as writer:
        writer.add_trade(trade_record)
        writer.transition_order(fill.order_id, rules.OrderStatus.FILLED, {})
        writer.open_position(position_record, stop_loss, take_profit)
    return trade_record, position_record


def close_position(
    store: DataModelStore,
    position_id: str,
    exit_price: Decimal,
    target: rules.PositionStatus = rules.PositionStatus.CLOSED,
    now: datetime | None = None,
) -> s.PositionRecord:
    """Close a position with realized pnl in quote asset units."""
    with store.read() as reader:
        entry_price, amount, fee = reader.position_for_close(position_id)
    pnl = rules.calculate_pnl(entry_price, exit_price, amount, fee)
    with store.write() as writer:
        return writer.close_position(
            position_id,
            target,
            exit_price,
            pnl,
            now or rules.utc_now(),
            {"exit_price": rules.format_decimal(exit_price), "pnl": rules.format_decimal(pnl)},
        )


def queue_alert(store: DataModelStore, alert: s.AlertInput) -> s.AlertRecord:
    """Append a queued operator alert."""
    record = s.AlertRecord(
        alert_id=rules.new_id(),
        run_id=alert.run_id,
        event_id=rules.new_id(),
        event_type=alert.event_type,
        channel=alert.channel,
        recipient_ref=alert.recipient_ref,
        status=rules.AlertStatus.QUEUED,
        created_at=alert.created_at,
    )
    with store.write() as writer:
        return writer.add_alert(record)


def mark_alert(
    store: DataModelStore,
    alert_id: str,
    target: rules.AlertStatus,
    sent_at: datetime | None = None,
    error: str | None = None,
) -> s.AlertRecord:
    """Move an alert to sent or failed with a redacted error."""
    with store.write() as writer:
        return writer.transition_alert(
            alert_id,
            target,
            {"status": target.value},
            sent_at=sent_at or rules.utc_now(),
            error=rules.redact_text(error) if error is not None else None,
        )
