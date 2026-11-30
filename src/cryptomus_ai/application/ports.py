"""In process ports for the append only data model."""

from contextlib import AbstractContextManager
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from cryptomus_ai.application import schemas as s
from cryptomus_ai.domain import data_model as rules


class DataModelWriter(Protocol):
    """Transactional writer that appends evidence and changes current state."""

    def append_event(self, envelope: s.EventEnvelope) -> s.EventRecord:
        """Append one redacted event and return its stored identity."""
        ...

    def add_config_version(
        self, record: s.ConfigVersionRecord, run_id: str
    ) -> s.ConfigVersionRecord:
        """Store a config version and its creation event."""
        ...

    def approve_config_version(
        self, config_version_id: str, approved_at: datetime, approval_ref: str
    ) -> s.ConfigVersionRecord:
        """Record reference only live approval."""
        ...

    def add_run(self, record: s.RunRecord) -> s.RunRecord:
        """Insert a run in the starting state."""
        ...

    def transition_run(
        self, run_id: str, target: rules.RunStatus, payload: dict[str, object]
    ) -> s.RunRecord:
        """Move a run to a valid next status with an event."""
        ...

    def add_candidate(self, record: s.CandidateRecord) -> s.CandidateRecord:
        """Insert a candidate or return the duplicate with an audit event."""
        ...

    def add_score(self, record: s.ScoreRecord) -> s.ScoreRecord:
        """Insert a score and its creation event."""
        ...

    def add_decision(self, record: s.DecisionRecord) -> s.DecisionRecord:
        """Insert a decision and its event in the caller transaction."""
        ...

    def add_order(self, record: s.OrderRecord) -> s.OrderRecord:
        """Insert a pending order or return the duplicate with an audit event."""
        ...

    def claim_order(
        self,
        order_id: str,
        owner: str,
        next_retry_at: datetime,
        last_error: str | None = None,
    ) -> s.OrderRecord:
        """Claim a pending order for the scheduler without changing status."""
        ...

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
        """Move an order to a valid next status with an event."""
        ...

    def add_trade(self, record: s.TradeRecord) -> s.TradeRecord:
        """Insert a fill or return the duplicate with an audit event."""
        ...

    def open_position(
        self,
        record: s.PositionRecord,
        stop_loss: Decimal | None = None,
        take_profit: Decimal | None = None,
    ) -> s.PositionRecord:
        """Open a position from a trade with its event."""
        ...

    def close_position(
        self,
        position_id: str,
        target: rules.PositionStatus,
        exit_price: Decimal,
        pnl: Decimal,
        closed_at: datetime,
        payload: dict[str, object],
    ) -> s.PositionRecord:
        """Close a position with realized pnl and its event."""
        ...

    def add_alert(self, record: s.AlertRecord) -> s.AlertRecord:
        """Insert a queued alert and its event."""
        ...

    def transition_alert(
        self,
        alert_id: str,
        target: rules.AlertStatus,
        payload: dict[str, object],
        *,
        sent_at: datetime | None = None,
        error: str | None = None,
    ) -> s.AlertRecord:
        """Move an alert to sent or failed with an event."""
        ...


class DataModelReader(Protocol):
    """Read side for event replay, projections, and summaries."""

    def list_events(
        self,
        run_id: str,
        cursor: str | None = None,
        limit: int = rules.DEFAULT_PAGE_LIMIT,
    ) -> s.Page[s.EventRecord]:
        """Return one bounded page of run events."""
        ...

    def replay_from_sequence(
        self, sequence: int, limit: int = rules.DEFAULT_PAGE_LIMIT
    ) -> s.Page[s.EventRecord]:
        """Return ordered events from an inclusive sequence with gap checks."""
        ...

    def open_positions(
        self,
        run_id: str,
        cursor: str | None = None,
        limit: int = rules.DEFAULT_PAGE_LIMIT,
    ) -> s.Page[s.PositionRecord]:
        """Return open positions ordered by open event sequence."""
        ...

    def recent_decisions(
        self,
        run_id: str,
        cursor: str | None = None,
        limit: int = rules.DEFAULT_PAGE_LIMIT,
    ) -> s.Page[s.DecisionRecord]:
        """Return the newest decisions for a run."""
        ...

    def alerts(
        self,
        run_id: str,
        cursor: str | None = None,
        limit: int = rules.DEFAULT_PAGE_LIMIT,
    ) -> s.Page[s.AlertRecord]:
        """Return the newest alerts for a run."""
        ...

    def run_summary(self, run_id: str) -> s.RunSummary:
        """Return run counts and realized pnl only."""
        ...

    def run_context(self, run_id: str) -> tuple[rules.TradingMode, str]:
        """Return the run mode and verbatim caps snapshot for decisions."""
        ...

    def order_context(self, order_id: str) -> tuple[str, rules.TradingMode]:
        """Return the run id and mode that own an order."""
        ...

    def position_for_close(self, position_id: str) -> tuple[Decimal, Decimal, Decimal]:
        """Return entry price, amount, and fee needed for realized pnl."""
        ...


class DataModelStore(Protocol):
    """Combined factory for transactional writes and bounded reads."""

    def write(self) -> AbstractContextManager[DataModelWriter]:
        """Open one transaction for an append and its state change."""
        ...

    def read(self) -> AbstractContextManager[DataModelReader]:
        """Open a read only context for projections and replay."""
        ...
