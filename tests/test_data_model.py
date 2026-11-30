"""Tests for the append only data model and its use cases."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from cryptomus_ai.application import data_model_service as service
from cryptomus_ai.application import schemas as s
from cryptomus_ai.config import Settings
from cryptomus_ai.domain import data_model as rules
from cryptomus_ai.infrastructure.migration_guard import (
    assert_safe_migration_state,
    migration_lock,
)
from cryptomus_ai.infrastructure.repair import repair_current_state
from cryptomus_ai.infrastructure.store import SqlAlchemyDataModelStore


@pytest.fixture
def store(tmp_path: Path) -> SqlAlchemyDataModelStore:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    settings = Settings(data_dir=data_dir, log_dir=tmp_path / "logs")
    instance = SqlAlchemyDataModelStore(settings.database_url)
    instance.create_schema()
    return instance


def make_run(store: SqlAlchemyDataModelStore) -> s.RunRecord:
    config = service.build_run_config(
        {"trading_mode": "paper", "api_key": "do-not-store-me"}, "0.1.0"
    )
    return service.start_run(store, config)


def make_candidate_input(
    moment: datetime,
    raw: str = '{"source":"dex"}',
    mint: str = "So11111111111111111111111111111111111111112",
    pool: str = "pool-1",
) -> s.CandidateInput:
    return s.CandidateInput(
        token_mint=mint,
        symbol="TEST",
        chain=rules.Chain.SOLANA,
        source="dexscreener",
        pool_address=pool,
        discovered_at=moment,
        price=Decimal("0.000000000000000123"),
        liquidity=Decimal("12000.50"),
        volume_24h=Decimal("900.75"),
        age_seconds=42,
        raw_payload=raw,
    )


def make_score_input(candidate_id: str, raw: str = '{"model":"ai"}') -> s.ScoreInput:
    return s.ScoreInput(
        candidate_id=candidate_id,
        model="test-model",
        prompt_version="v1",
        input_hash=rules.input_hash(candidate_id, "prompt"),
        score=Decimal("0.91"),
        confidence=Decimal("0.82"),
        verdict=rules.ScoreVerdict.TRADE,
        explanation="looks good",
        cost_usd=Decimal("0.0001"),
        latency_ms=120,
        raw_response=raw,
    )


def make_quote() -> s.QuoteInput:
    return s.QuoteInput(
        quote_id="quote-1",
        side=rules.OrderSide.BUY,
        amount_in=Decimal("1.25"),
        expected_amount_out=Decimal("125.5"),
    )


def test_happy_path_replays_all_steps(store: SqlAlchemyDataModelStore) -> None:
    run = make_run(store)
    with store.read() as reader:
        _, caps = reader.run_context(run.run_id)
    assert json.loads(caps) == {"schema_version": 1, "values": {}}

    moment = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
    candidate = service.record_candidate(store, run.run_id, make_candidate_input(moment))
    score = service.record_score(store, make_score_input(candidate.candidate_id))
    decision, order = service.record_decision(
        store,
        s.DecisionInput(
            run_id=run.run_id,
            candidate_id=candidate.candidate_id,
            action=rules.DecisionAction.TRADE,
            reason=rules.DecisionReason.ACCEPTED,
            caps_snapshot="unused",
            score_id=score.score_id,
            quote=make_quote(),
        ),
        rules.ScoreVerdict.TRADE,
    )
    assert decision.reason is rules.DecisionReason.ACCEPTED
    assert decision.caps_snapshot == caps
    assert order is not None
    assert order.status is rules.OrderStatus.PENDING
    assert order.placed_at is None
    assert order.mode is rules.TradingMode.PAPER

    placed = service.place_order(store, order.order_id, "provider-order-1")
    assert placed.placed_at is not None
    assert placed.provider_reference == "provider-order-1"

    fill = s.FillInput(
        order_id=order.order_id,
        filled_amount_in=Decimal("1.25"),
        filled_amount_out=Decimal("125.5"),
        fee=Decimal("0.001"),
        fee_asset=rules.FeeAsset.SOL,
        filled_at=moment + timedelta(minutes=1),
    )
    trade, position = service.record_fill(
        store, fill, candidate.token_mint, Decimal("0.10"), Decimal("2.00")
    )
    assert trade.signature == f"paper:{order.order_id}"
    assert trade.price == Decimal("100.400000000000000000")

    closed = service.close_position(store, position.position_id, Decimal("110"))
    expected_pnl = (Decimal("110") - trade.price) * Decimal("1.25") - (
        Decimal("0.001") * Decimal("110")
    )
    assert closed.pnl == expected_pnl
    assert closed.status is rules.PositionStatus.CLOSED

    with store.read() as reader:
        page = reader.replay_from_sequence(1, 100)
        summary = reader.run_summary(run.run_id)
        positions = reader.open_positions(run.run_id, None, 100)
    assert [event.event_type for event in page.items] == [
        rules.EventType.CONFIG_VERSION_CREATED,
        rules.EventType.RUN_STARTED,
        rules.EventType.CANDIDATE_FOUND,
        rules.EventType.SCORE_CREATED,
        rules.EventType.DECISION_MADE,
        rules.EventType.ORDER_PENDING,
        rules.EventType.ORDER_PLACED,
        rules.EventType.ORDER_FILLED,
        rules.EventType.POSITION_OPENED,
        rules.EventType.POSITION_CLOSED,
    ]
    assert all(event.payload_hash for event in page.items)
    assert summary.trade_count == 1
    assert summary.realized_pnl == expected_pnl
    assert positions.items == []


def test_provider_error_skip_has_no_order(store: SqlAlchemyDataModelStore) -> None:
    run = make_run(store)
    candidate = service.record_candidate(
        store, run.run_id, make_candidate_input(datetime(2026, 11, 30, 12, 0, tzinfo=UTC))
    )
    decision, order = service.record_decision(
        store,
        s.DecisionInput(
            run_id=run.run_id,
            candidate_id=candidate.candidate_id,
            action=rules.DecisionAction.SKIP,
            reason=rules.DecisionReason.PROVIDER_ERROR,
            caps_snapshot="unused",
            provider_name="scoring-adapter",
            provider_error="failed with api_key=sk-abcdefghijklmnop",
        ),
        None,
    )
    assert order is None
    assert decision.reason is rules.DecisionReason.PROVIDER_ERROR
    assert decision.score_id is None
    assert decision.provider_error is not None
    assert "sk-abcdefghijklmnop" not in decision.provider_error
    assert rules.REDACTED_VALUE in decision.provider_error
    with store.read() as reader:
        events = reader.list_events(run.run_id, None, 100)
        summary = reader.run_summary(run.run_id)
    assert rules.EventType.ORDER_PENDING not in [event.event_type for event in events.items]
    assert summary.trade_count == 0


def test_trade_decision_requires_verdict_and_quote(store: SqlAlchemyDataModelStore) -> None:
    run = make_run(store)
    candidate = service.record_candidate(
        store, run.run_id, make_candidate_input(datetime(2026, 11, 30, 12, 0, tzinfo=UTC))
    )
    with pytest.raises(rules.InvalidTransitionError):
        service.record_decision(
            store,
            s.DecisionInput(
                run_id=run.run_id,
                candidate_id=candidate.candidate_id,
                action=rules.DecisionAction.TRADE,
                reason=rules.DecisionReason.ACCEPTED,
                caps_snapshot="unused",
                quote=make_quote(),
            ),
            rules.ScoreVerdict.WATCH,
        )


def test_duplicate_order_and_trade_emit_audit_events(store: SqlAlchemyDataModelStore) -> None:
    run = make_run(store)
    moment = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
    candidate = service.record_candidate(store, run.run_id, make_candidate_input(moment))
    score = service.record_score(store, make_score_input(candidate.candidate_id))
    _, order = service.record_decision(
        store,
        s.DecisionInput(
            run_id=run.run_id,
            candidate_id=candidate.candidate_id,
            action=rules.DecisionAction.TRADE,
            reason=rules.DecisionReason.ACCEPTED,
            caps_snapshot="unused",
            score_id=score.score_id,
            quote=make_quote(),
        ),
        rules.ScoreVerdict.TRADE,
    )
    assert order is not None
    duplicate_order = order.model_copy(update={"order_id": rules.new_id()})
    with store.write() as writer:
        repeated = writer.add_order(duplicate_order)
    assert repeated.order_id == order.order_id

    placed = service.place_order(store, order.order_id, "provider-order-1")
    assert placed.status is rules.OrderStatus.PLACED
    trade, _ = service.record_fill(
        store,
        s.FillInput(
            order_id=order.order_id,
            signature="sig-1",
            filled_amount_in=Decimal("1.25"),
            filled_amount_out=Decimal("125.5"),
            fee=Decimal("0"),
            fee_asset=rules.FeeAsset.SOL,
            filled_at=moment,
        ),
        candidate.token_mint,
    )
    duplicate_trade = trade.model_copy(update={"trade_id": rules.new_id()})
    with store.write() as writer:
        repeated_trade = writer.add_trade(duplicate_trade)
    assert repeated_trade.trade_id == trade.trade_id

    with store.read() as reader:
        events = reader.list_events(run.run_id, None, 100)
    audits = [
        event for event in events.items if event.event_type is rules.EventType.DUPLICATE_IGNORED
    ]
    assert len(audits) == 2
    assert any("original_order_id" in event.payload for event in audits)
    assert any("original_trade_id" in event.payload for event in audits)


def test_candidate_dedupe_window(store: SqlAlchemyDataModelStore) -> None:
    run = make_run(store)
    moment = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
    first = service.record_candidate(store, run.run_id, make_candidate_input(moment))
    second = service.record_candidate(
        store, run.run_id, make_candidate_input(moment + timedelta(seconds=59))
    )
    third = service.record_candidate(
        store, run.run_id, make_candidate_input(moment + timedelta(seconds=61))
    )
    assert second.candidate_id == first.candidate_id
    assert third.candidate_id != first.candidate_id
    with store.read() as reader:
        events = reader.list_events(run.run_id, None, 100)
    assert (
        sum(1 for event in events.items if event.event_type is rules.EventType.DUPLICATE_IGNORED)
        == 1
    )


def test_decimal_contract_and_secret_scan(store: SqlAlchemyDataModelStore) -> None:
    with pytest.raises(ValueError):
        rules.validate_decimal(Decimal("NaN"))
    with pytest.raises(ValueError):
        rules.validate_decimal(Decimal("Infinity"))
    precise = Decimal("0.000000000000000123")
    assert rules.format_decimal(precise) == "0.000000000000000123"

    run = make_run(store)
    payload = {"nested": {"mnemonic": "word1 word2", "token": "abc123"}, "token_mint": "keep-me"}
    with store.write() as writer:
        event = writer.append_event(
            s.EventEnvelope(
                event_type=rules.EventType.RUN_FAILED,
                entity_type=rules.EntityType.RUN,
                entity_id=run.run_id,
                run_id=run.run_id,
                occurred_at=rules.utc_now(),
                payload=payload,
            )
        )
    assert event.payload["nested"]["mnemonic"] == rules.REDACTED_VALUE
    assert event.payload["token_mint"] == "keep-me"

    with store.engine.connect() as connection:
        raw_payloads = connection.execute(text("SELECT payload FROM events")).scalars().all()
    assert all("word1 word2" not in value for value in raw_payloads)
    assert all("abc123" not in value for value in raw_payloads)
    with store.read() as reader:
        stored = reader.replay_from_sequence(event.sequence, 1)
    assert "word1 word2" not in json.dumps(stored.items[0].payload)
    assert "abc123" not in json.dumps(stored.items[0].payload)


def test_pagination_bounds_and_sequence_gap(store: SqlAlchemyDataModelStore) -> None:
    run = make_run(store)
    with store.read() as reader:
        with pytest.raises(ValueError):
            reader.list_events(run.run_id, None, 501)
    for _ in range(2):
        with store.write() as writer:
            writer.append_event(
                s.EventEnvelope(
                    event_type=rules.EventType.RUN_FAILED,
                    entity_type=rules.EntityType.RUN,
                    entity_id=run.run_id,
                    run_id=run.run_id,
                    occurred_at=rules.utc_now(),
                    payload={},
                )
            )
    with store.engine.begin() as connection:
        connection.execute(text("DELETE FROM events WHERE sequence = 2"))
    with store.read() as reader:
        with pytest.raises(rules.SequenceGapError):
            reader.replay_from_sequence(1, 100)


def test_migration_state_fails_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir = tmp_path / "data"
    settings = Settings(data_dir=data_dir, log_dir=tmp_path / "logs")

    with migration_lock(settings) as lock_path:
        assert lock_path.exists()
    assert not lock_path.exists()

    engine = create_engine(settings.database_url)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
        connection.execute(text("INSERT INTO alembic_version VALUES ('not-a-real-revision')"))
    engine.dispose()
    with pytest.raises(rules.MigrationError):
        assert_safe_migration_state(settings)

    scripts = tmp_path / "scripts"
    versions = scripts / "versions"
    versions.mkdir(parents=True)
    for revision in ("aaaaaaaaaaaa", "bbbbbbbbbbbb"):
        (versions / f"{revision}.py").write_text(
            f"revision = '{revision}'\ndown_revision = None\n",
            encoding="utf-8",
        )
    config = Config()
    config.set_main_option("script_location", str(scripts))
    monkeypatch.setattr(
        "cryptomus_ai.infrastructure.migration_guard.build_migration_config",
        lambda _settings: config,
    )
    with pytest.raises(rules.MigrationError):
        assert_safe_migration_state(settings)


def test_repair_restores_mutable_state_from_events(store: SqlAlchemyDataModelStore) -> None:
    run = make_run(store)
    moment = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
    candidate = service.record_candidate(store, run.run_id, make_candidate_input(moment))
    score = service.record_score(store, make_score_input(candidate.candidate_id))
    _, order = service.record_decision(
        store,
        s.DecisionInput(
            run_id=run.run_id,
            candidate_id=candidate.candidate_id,
            action=rules.DecisionAction.TRADE,
            reason=rules.DecisionReason.ACCEPTED,
            caps_snapshot="unused",
            score_id=score.score_id,
            quote=make_quote(),
        ),
        rules.ScoreVerdict.TRADE,
    )
    assert order is not None
    service.place_order(store, order.order_id, "provider-order-1")
    _, position = service.record_fill(
        store,
        s.FillInput(
            order_id=order.order_id,
            filled_amount_in=Decimal("1.25"),
            filled_amount_out=Decimal("125.5"),
            fee=Decimal("0"),
            fee_asset=rules.FeeAsset.SOL,
            filled_at=moment,
        ),
        candidate.token_mint,
    )
    closed = service.close_position(store, position.position_id, Decimal("110"))

    with store.engine.begin() as connection:
        connection.execute(text("UPDATE runs SET status = 'starting'"))
        connection.execute(text("UPDATE orders SET status = 'pending', placed_at = NULL"))
        connection.execute(text("UPDATE positions SET status = 'open', pnl = NULL"))

    database = Path(str(store.engine.url.database))
    settings = Settings(data_dir=database.parent, log_dir=database.parent / "logs")
    repair_current_state(settings)

    with store.read() as reader:
        restored_run = reader.run_summary(run.run_id)
        restored_positions = reader.open_positions(run.run_id, None, 100)
    assert restored_run.status is rules.RunStatus.RUNNING
    assert restored_run.realized_pnl == closed.pnl
    assert restored_positions.items == []
    with store.engine.connect() as connection:
        status, placed_at = connection.execute(
            text("SELECT status, placed_at FROM orders WHERE order_id = :order_id"),
            {"order_id": order.order_id},
        ).one()
    assert status == rules.OrderStatus.FILLED.value
    assert placed_at is not None


def test_startup_migration_creates_all_ten_tables(tmp_path: Path) -> None:
    from cryptomus_ai.infrastructure.db import run_migrations

    settings = Settings(data_dir=tmp_path / "data", log_dir=tmp_path / "logs")
    run_migrations(settings)
    engine = create_engine(settings.database_url)
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    assert {
        "events",
        "runs",
        "config_versions",
        "candidates",
        "scores",
        "decisions",
        "orders",
        "trades",
        "positions",
        "alerts",
    } <= tables


def test_position_open_event_id_matches_opened_event(store: SqlAlchemyDataModelStore) -> None:
    # covers: AC-2, AC-12
    run = make_run(store)
    moment = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
    candidate = service.record_candidate(store, run.run_id, make_candidate_input(moment))
    score = service.record_score(store, make_score_input(candidate.candidate_id))
    _, order = service.record_decision(
        store,
        s.DecisionInput(
            run_id=run.run_id,
            candidate_id=candidate.candidate_id,
            action=rules.DecisionAction.TRADE,
            reason=rules.DecisionReason.ACCEPTED,
            caps_snapshot="unused",
            score_id=score.score_id,
            quote=make_quote(),
        ),
        rules.ScoreVerdict.TRADE,
    )
    assert order is not None
    service.place_order(store, order.order_id, "provider-order-1")
    _, position = service.record_fill(
        store,
        s.FillInput(
            order_id=order.order_id,
            filled_amount_in=Decimal("1.25"),
            filled_amount_out=Decimal("125.5"),
            fee=Decimal("0"),
            fee_asset=rules.FeeAsset.SOL,
            filled_at=moment,
        ),
        candidate.token_mint,
    )
    with store.read() as reader:
        events = reader.list_events(run.run_id, None, 100).items
    opened = next(event for event in events if event.event_type is rules.EventType.POSITION_OPENED)
    assert position.open_event_id == opened.event_id


def test_read_views_default_to_one_hundred(store: SqlAlchemyDataModelStore) -> None:
    # covers: AC-10
    run = make_run(store)
    with store.read() as reader:
        events = reader.list_events(run.run_id)
        replay = reader.replay_from_sequence(1)
        positions = reader.open_positions(run.run_id)
        decisions = reader.recent_decisions(run.run_id)
        alerts = reader.alerts(run.run_id)
    assert isinstance(events, s.Page)
    assert isinstance(replay, s.Page)
    assert isinstance(positions, s.Page)
    assert isinstance(decisions, s.Page)
    assert isinstance(alerts, s.Page)
    assert events.items


def test_raw_text_and_nested_payload_secrets_are_redacted(store: SqlAlchemyDataModelStore) -> None:
    # covers: AC-7
    run = make_run(store)
    private_key = "PRIVATE_VERIFY_9f3a7c"
    bot_token = "BOT_VERIFY_7b2d4e"
    bearer = "BEARER_VERIFY_5c1a9f"
    api_key = "APIKEY_VERIFY_6d8b2c"
    raw_payload = json.dumps({"private_key": private_key, "nested": {"bot_token": bot_token}})
    service.record_candidate(
        store,
        run.run_id,
        make_candidate_input(
            datetime(2026, 11, 30, 12, 0, tzinfo=UTC),
            raw=raw_payload,
            mint="So9999999999999999999999999999999999999999",
        ),
    )
    with store.write() as writer:
        event = writer.append_event(
            s.EventEnvelope(
                event_type=rules.EventType.RUN_FAILED,
                entity_type=rules.EntityType.RUN,
                entity_id=run.run_id,
                run_id=run.run_id,
                occurred_at=rules.utc_now(),
                payload={
                    "raw": f"Authorization: Bearer {bearer} api_key={api_key}",
                    "token_mint": "keep-me",
                },
            )
        )
    secrets = (private_key, bot_token, bearer, api_key)
    leaks: list[str] = []
    with store.engine.connect() as connection:
        for table in ("candidates", "events", "scores", "decisions", "orders", "alerts"):
            columns = inspect(connection).get_columns(table)
            for column in columns:
                if column["type"].python_type is not str:
                    continue
                values = connection.execute(
                    text(f'SELECT "{column["name"]}" FROM "{table}"')
                ).scalars()
                for value in values:
                    if isinstance(value, str) and any(secret in value for secret in secrets):
                        leaks.append(f"{table}.{column['name']}")
    assert event.payload["token_mint"] == "keep-me"
    assert rules.REDACTED_VALUE in str(event.payload["raw"])
    assert leaks == []


def test_identical_config_hash_reuses_config_version(store: SqlAlchemyDataModelStore) -> None:
    # covers: AC-1, AC-4, AC-12
    first = make_run(store)
    second = make_run(store)
    assert first.config_version_id == second.config_version_id
    with store.read() as reader:
        events = reader.list_events(second.run_id, None, 100).items
    assert not any(event.event_type is rules.EventType.CONFIG_VERSION_CREATED for event in events)
    assert any(event.event_type is rules.EventType.DUPLICATE_IGNORED for event in events)


def test_claim_error_is_redacted_before_storage(store: SqlAlchemyDataModelStore) -> None:
    # covers: AC-7, AC-8
    run = make_run(store)
    moment = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
    candidate = service.record_candidate(store, run.run_id, make_candidate_input(moment))
    score = service.record_score(store, make_score_input(candidate.candidate_id))
    _, order = service.record_decision(
        store,
        s.DecisionInput(
            run_id=run.run_id,
            candidate_id=candidate.candidate_id,
            action=rules.DecisionAction.TRADE,
            reason=rules.DecisionReason.ACCEPTED,
            caps_snapshot="unused",
            score_id=score.score_id,
            quote=make_quote(),
        ),
        rules.ScoreVerdict.TRADE,
    )
    assert order is not None
    secret = "RETRYSECRET_123"
    claimed = service.claim_order(
        store,
        order.order_id,
        "worker-1",
        moment + timedelta(minutes=1),
        f"api_key={secret}",
    )
    assert secret not in (claimed.last_error or "")
    assert rules.REDACTED_VALUE in (claimed.last_error or "")
    with store.engine.connect() as connection:
        stored = connection.execute(
            text("SELECT last_error FROM orders WHERE order_id = :order_id"),
            {"order_id": order.order_id},
        ).scalar_one()
    assert secret not in stored
