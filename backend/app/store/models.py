from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.infra.db import Base
from app.scenario.bundle_registry import resolve_default_scenario_id


class PlaySession(Base):
    __tablename__ = "play_sessions"
    __table_args__ = (Index("ix_play_run_actor", "run_id", "agent_id", unique=True),)
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(10))
    agent_id: Mapped[str | None] = mapped_column(String(64))
    expires: Mapped[int] = mapped_column(Integer)
    queued_tick: Mapped[int | None] = mapped_column(Integer)
    action: Mapped[dict[str, str | None] | None] = mapped_column(JSON)


class SimulationRun(Base):
    __tablename__ = "simulation_runs"
    __table_args__ = (Index("ix_simulation_runs_status", "status"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="draft")
    scenario_type: Mapped[str] = mapped_column(String(30), default=resolve_default_scenario_id)
    current_tick: Mapped[int] = mapped_column(Integer, default=0)
    tick_minutes: Mapped[int] = mapped_column(Integer, default=5)
    world_seed: Mapped[int | None] = mapped_column(Integer)
    # 标记服务重启前是否在运行中，用于一键恢复
    was_running_before_restart: Mapped[bool] = mapped_column(default=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    elapsed_seconds: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class Agent(Base):
    __tablename__ = "agents"
    __table_args__ = (
        Index("ix_agents_run_id", "run_id"),
        Index("ix_agents_run_id_name", "run_id", "name"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    occupation: Mapped[str | None] = mapped_column(String(100))
    home_location_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"))
    current_location_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"))
    current_goal: Mapped[str | None] = mapped_column(String(255))
    personality: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    profile: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    movement: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    activity: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    current_plan: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class Location(Base):
    __tablename__ = "locations"
    __table_args__ = (Index("ix_locations_run_id", "run_id"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    location_type: Mapped[str] = mapped_column(String(50))
    x: Mapped[int] = mapped_column(Integer, default=0)
    y: Mapped[int] = mapped_column(Integer, default=0)
    capacity: Mapped[int] = mapped_column(Integer, default=10)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        Index("ix_events_run_id_tick_no", "run_id", "tick_no"),
        Index("ix_events_run_id_event_type", "run_id", "event_type"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    tick_no: Mapped[int] = mapped_column(Integer, default=0)
    world_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    actor_agent_id: Mapped[str | None] = mapped_column(ForeignKey("agents.id"))
    target_agent_id: Mapped[str | None] = mapped_column(ForeignKey("agents.id"))
    location_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"))
    importance: Mapped[float] = mapped_column(Float, default=0.0)
    visibility: Mapped[str] = mapped_column(String(30), default="public")
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Relationship(Base):
    __tablename__ = "relationships"
    __table_args__ = (
        Index("ix_relationships_run_id_agent_id", "run_id", "agent_id"),
        Index("ix_relationships_pair", "run_id", "agent_id", "other_agent_id", unique=True),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"), nullable=False)
    other_agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"), nullable=False)
    familiarity: Mapped[float] = mapped_column(Float, default=0.0)
    trust: Mapped[float] = mapped_column(Float, default=0.0)
    affinity: Mapped[float] = mapped_column(Float, default=0.0)
    relation_type: Mapped[str] = mapped_column(String(30), default="stranger")
    last_interaction_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class GovernanceRecord(Base):
    __tablename__ = "governance_records"
    __table_args__ = (
        Index("ix_governance_records_run_id_tick_no", "run_id", "tick_no"),
        Index("ix_governance_records_run_id_agent_id", "run_id", "agent_id"),
        Index("ix_governance_records_source_event_id", "source_event_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"), nullable=False)
    tick_no: Mapped[int] = mapped_column(Integer, default=0)
    source_event_id: Mapped[str | None] = mapped_column(ForeignKey("events.id"))
    location_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"))
    action_type: Mapped[str] = mapped_column(String(50), nullable=False)
    decision: Mapped[str] = mapped_column(String(30), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255))
    observed: Mapped[bool] = mapped_column(default=False)
    observation_score: Mapped[float] = mapped_column(Float, default=0.0)
    intervention_score: Mapped[float] = mapped_column(Float, default=0.0)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class GovernanceCase(Base):
    """Groups multiple governance records into a single case for an agent."""

    __tablename__ = "governance_cases"
    __table_args__ = (
        Index("ix_governance_cases_run_id", "run_id"),
        Index("ix_governance_cases_run_id_agent_id", "run_id", "agent_id"),
        Index("ix_governance_cases_run_id_agent_id_status", "run_id", "agent_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30), default="open"
    )  # open / warned / restricted / closed
    opened_tick: Mapped[int] = mapped_column(Integer, default=0)
    last_updated_tick: Mapped[int] = mapped_column(Integer, default=0)
    primary_reason: Mapped[str] = mapped_column(String(255), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), default="low")  # low / medium / high
    record_count: Mapped[int] = mapped_column(Integer, default=0)
    active_restriction_count: Mapped[int] = mapped_column(Integer, default=0)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class GovernanceRestriction(Base):
    """Represents an active restriction on an agent from a governance case."""

    __tablename__ = "governance_restrictions"
    __table_args__ = (
        Index("ix_governance_restrictions_run_id", "run_id"),
        Index("ix_governance_restrictions_run_id_agent_id", "run_id", "agent_id"),
        Index("ix_governance_restrictions_agent_active", "agent_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"), nullable=False)
    case_id: Mapped[str | None] = mapped_column(ForeignKey("governance_cases.id"), nullable=True)
    restriction_type: Mapped[str] = mapped_column(
        String(30), nullable=False
    )  # work_ban / location_ban / heightened_watch
    status: Mapped[str] = mapped_column(String(20), default="active")  # active / expired / lifted
    scope_type: Mapped[str] = mapped_column(
        String(20), default="action"
    )  # action / location / world
    scope_value: Mapped[str] = mapped_column(String(100), nullable=True)  # e.g., "work", "loc_cafe"
    reason: Mapped[str | None] = mapped_column(String(255))
    start_tick: Mapped[int] = mapped_column(Integer, default=0)
    end_tick: Mapped[int | None] = mapped_column(Integer, nullable=True)
    severity: Mapped[str] = mapped_column(String(20), default="low")  # low / medium / high
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AgentEconomicState(Base):
    """Tracks economic state for an agent: cash, employment, food/housing security.

    ``cash_cents`` (integer cents) is the storage of record; the ``cash``
    property is a float currency-unit view kept for API and test compatibility.
    The ledger (``LedgerEntry``) is the source of truth for money movement;
    this row is a projection maintained in the same transaction.
    """

    __tablename__ = "agent_economic_states"
    __table_args__ = (
        Index("ix_agent_economic_states_run_id_agent_id", "run_id", "agent_id", unique=True),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"), nullable=False)
    cash_cents: Mapped[int] = mapped_column(Integer, default=10000)
    employment_status: Mapped[str] = mapped_column(
        String(20), default="stable"
    )  # stable / unstable / suspended
    food_security: Mapped[float] = mapped_column(Float, default=1.0)  # 0.0 to 1.0
    housing_security: Mapped[float] = mapped_column(Float, default=1.0)  # 0.0 to 1.0
    work_restriction_until_tick: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_income_tick: Mapped[int | None] = mapped_column(Integer, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    @property
    def cash(self) -> float | None:
        """Float currency-unit view of ``cash_cents`` (None before first flush)."""
        if self.cash_cents is None:
            return None
        return self.cash_cents / 100

    @cash.setter
    def cash(self, value: float) -> None:
        self.cash_cents = round(value * 100)


class LedgerEntry(Base):
    """Append-only record of one fund movement between accounts.

    Accounts are keyed ``agent:<id>`` / ``business:<id>`` / ``system:external``.
    ``amount_cents`` is always positive; direction is expressed by from/to, so
    every entry is zero-sum across accounts by construction.
    """

    __tablename__ = "ledger_entries"
    __table_args__ = (
        Index("ix_ledger_entries_run_id_tick_no", "run_id", "tick_no"),
        Index("ix_ledger_entries_run_id_from_account", "run_id", "from_account"),
        Index("ix_ledger_entries_run_id_to_account", "run_id", "to_account"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    tick_no: Mapped[int] = mapped_column(Integer, default=0)
    from_account: Mapped[str] = mapped_column(String(80), nullable=False)
    to_account: Mapped[str] = mapped_column(String(80), nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # seed_capital / work_income / living_cost / ...
    ref_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    ref_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Asset(Base):
    """An ownable world object (Economy Phase 1 M2).

    Every asset has a spatial anchor (``location_id`` for houses/shops; cars
    carry their bonus in ``attributes`` and move with the owner). Ownership
    transfers are settled through the ledger in the same tick transaction.
    """

    __tablename__ = "assets"
    __table_args__ = (
        Index("ix_assets_run_id", "run_id"),
        Index("ix_assets_run_id_owner", "run_id", "owner_agent_id"),
        Index("ix_assets_run_id_kind", "run_id", "kind"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # house / car / shop
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    owner_agent_id: Mapped[str | None] = mapped_column(
        ForeignKey("agents.id"), nullable=True
    )  # null = unowned (initial market supply / foreclosed)
    location_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"), nullable=True)
    attributes_json: Mapped[dict[str, Any]] = mapped_column("attributes", JSON, default=dict)
    acquired_tick: Mapped[int | None] = mapped_column(Integer, nullable=True)
    acquisition_reason: Mapped[str | None] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MarketListing(Base):
    """A sell offer for one asset; the sold-price history is the belief-ready
    market time series (FEATURE_ECONOMY.md §3.1 constraint 1)."""

    __tablename__ = "market_listings"
    __table_args__ = (
        Index("ix_market_listings_run_id_status", "run_id", "status"),
        Index("ix_market_listings_run_id_asset", "run_id", "asset_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"), nullable=False)
    seller_agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"), nullable=False)
    asking_price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(10), default="open")  # open / sold / cancelled
    created_tick: Mapped[int] = mapped_column(Integer, default=0)
    sold_tick: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sold_price_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    buyer_agent_id: Mapped[str | None] = mapped_column(ForeignKey("agents.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RuleProposal(Base):
    """A validated request to change runtime policy for one simulation run.

    Proposals are separate from ``rules.yml``. The scenario bundle remains the
    immutable baseline and a proposal can only reference a whitelisted runtime
    template.
    """

    __tablename__ = "rule_proposals"
    __table_args__ = (
        Index("ix_rule_proposals_run_id_status", "run_id", "status"),
        Index("ix_rule_proposals_run_id_created_tick", "run_id", "created_tick"),
        Index("ix_rule_proposals_proposer_agent_id", "proposer_agent_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    proposer_agent_id: Mapped[str | None] = mapped_column(ForeignKey("agents.id"), nullable=True)
    source_event_id: Mapped[str | None] = mapped_column(ForeignKey("events.id"), nullable=True)
    template_id: Mapped[str] = mapped_column(String(50), nullable=False)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    scope: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    risk_level: Mapped[str] = mapped_column(String(20), default="low")
    priority: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(30), default="draft")
    requested_start_tick: Mapped[int] = mapped_column(Integer, default=0)
    requested_end_tick: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_tick: Mapped[int] = mapped_column(Integer, default=0)
    reviewed_tick: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reviewed_by_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    reviewed_by_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    review_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RuleOverlay(Base):
    """A runtime rule overlay approved for a single simulation run."""

    __tablename__ = "rule_overlays"
    __table_args__ = (
        Index("ix_rule_overlays_run_id_status", "run_id", "status"),
        Index("ix_rule_overlays_run_id_ticks", "run_id", "start_tick", "end_tick"),
        Index("ix_rule_overlays_run_id_template", "run_id", "template_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    proposal_id: Mapped[str | None] = mapped_column(ForeignKey("rule_proposals.id"), nullable=True)
    source_event_id: Mapped[str | None] = mapped_column(ForeignKey("events.id"), nullable=True)
    template_id: Mapped[str] = mapped_column(String(50), nullable=False)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    scope: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(30), default="approved")
    risk_level: Mapped[str] = mapped_column(String(20), default="low")
    priority: Mapped[int] = mapped_column(Integer, default=0)
    start_tick: Mapped[int] = mapped_column(Integer, default=0)
    end_tick: Mapped[int | None] = mapped_column(Integer, nullable=True)
    approved_by_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    approved_by_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    activated_tick: Mapped[int | None] = mapped_column(Integer, nullable=True)
    revoked_tick: Mapped[int | None] = mapped_column(Integer, nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RuleDecisionLog(Base):
    """Append-only audit trail for proposal and overlay lifecycle changes."""

    __tablename__ = "rule_decision_logs"
    __table_args__ = (
        Index("ix_rule_decision_logs_run_id_tick_no", "run_id", "tick_no"),
        Index("ix_rule_decision_logs_proposal_id", "proposal_id"),
        Index("ix_rule_decision_logs_overlay_id", "overlay_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    proposal_id: Mapped[str | None] = mapped_column(ForeignKey("rule_proposals.id"), nullable=True)
    overlay_id: Mapped[str | None] = mapped_column(ForeignKey("rule_overlays.id"), nullable=True)
    tick_no: Mapped[int] = mapped_column(Integer, default=0)
    decision: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(30), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EconomicEffectLog(Base):
    """Logs economic effect events for an agent."""

    __tablename__ = "economic_effect_logs"
    __table_args__ = (
        Index("ix_economic_effect_logs_run_id_agent_id", "run_id", "agent_id"),
        Index("ix_economic_effect_logs_run_id_tick_no", "run_id", "tick_no"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"), nullable=False)
    case_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tick_no: Mapped[int] = mapped_column(Integer, default=0)
    effect_type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # daily_work_income / governance_work_loss / manual_support
    cash_delta: Mapped[float] = mapped_column(Float, default=0.0)
    food_security_delta: Mapped[float] = mapped_column(Float, default=0.0)
    housing_security_delta: Mapped[float] = mapped_column(Float, default=0.0)
    employment_status_before: Mapped[str | None] = mapped_column(String(20), nullable=True)
    employment_status_after: Mapped[str | None] = mapped_column(String(20), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Memory(Base):
    __tablename__ = "memories"
    __table_args__ = (
        Index("ix_memories_agent_id_created_at", "agent_id", "created_at"),
        Index("ix_memories_run_id_memory_type", "run_id", "memory_type"),
        Index("ix_memories_agent_id_category", "agent_id", "memory_category"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"), nullable=False)
    tick_no: Mapped[int] = mapped_column(Integer, default=0)
    memory_type: Mapped[str] = mapped_column(String(30), nullable=False)
    memory_category: Mapped[str] = mapped_column(String(20), default="short_term")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(String(500))
    importance: Mapped[float] = mapped_column(Float, default=0.0)
    event_importance: Mapped[float] = mapped_column(Float, default=0.0)
    self_relevance: Mapped[float] = mapped_column(Float, default=0.0)
    belief_confidence: Mapped[float] = mapped_column(Float, default=1.0)
    emotional_valence: Mapped[float] = mapped_column(Float, default=0.0)
    streak_count: Mapped[int] = mapped_column(Integer, default=1)
    last_tick_no: Mapped[int | None] = mapped_column(Integer)
    retrieval_count: Mapped[int] = mapped_column(Integer, default=0)
    last_accessed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    related_agent_id: Mapped[str | None] = mapped_column(ForeignKey("agents.id"))
    location_id: Mapped[str | None] = mapped_column(ForeignKey("locations.id"))
    source_event_id: Mapped[str | None] = mapped_column(ForeignKey("events.id"))
    consolidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AgentGrowth(Base):
    """Private, append-only revisions of one resident's subjective knowledge."""

    __tablename__ = "agent_growth"
    __table_args__ = (
        Index("ix_growth_revision", "run_id", "agent_id", "kind", "topic", "tick_no", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.id"), nullable=False)
    tick_no: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(16))
    topic: Mapped[str] = mapped_column(String(64))
    source_event_id: Mapped[str] = mapped_column(ForeignKey("events.id"))
    previous_id: Mapped[str | None] = mapped_column(String(36))
    details: Mapped[dict[str, Any]] = mapped_column(JSON)


class LlmCall(Base):
    """LLM 调用记录 - 统计 token 消耗和费用"""

    __tablename__ = "llm_calls"
    __table_args__ = (
        Index("ix_llm_calls_run_id", "run_id"),
        Index("ix_llm_calls_run_id_agent_id", "run_id", "agent_id"),
        Index("ix_llm_calls_run_id_trace_id", "run_id", "trace_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("simulation_runs.id", ondelete="CASCADE"), nullable=False
    )
    agent_id: Mapped[str | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"), nullable=True
    )
    task_type: Mapped[str] = mapped_column(String(30), nullable=False)  # planner/reactor/reflector
    backend: Mapped[str | None] = mapped_column(String(30), nullable=True)
    provider: Mapped[str | None] = mapped_column(String(30), nullable=True)
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="success")
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    node_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    attempt_no: Mapped[int] = mapped_column(Integer, default=1)
    exception_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    fallback_from: Mapped[str | None] = mapped_column(String(50), nullable=True)
    decision_report: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    tick_no: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    reasoning_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_creation_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DirectorMemory(Base):
    """导演干预记忆 - 记录导演的决策历史和干预效果"""

    __tablename__ = "director_memories"
    __table_args__ = (
        Index("ix_director_memories_run_id_tick_no", "run_id", "tick_no"),
        Index("ix_director_memories_run_id_scene_goal", "run_id", "scene_goal"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("simulation_runs.id"), nullable=False)
    tick_no: Mapped[int] = mapped_column(Integer, default=0)
    # 场景目标
    scene_goal: Mapped[str] = mapped_column(String(50), nullable=False)
    # 目标 agent
    target_agent_ids: Mapped[str] = mapped_column(Text, nullable=False)  # JSON array
    # 干预优先级
    priority: Mapped[str] = mapped_column(String(20), default="advisory")
    urgency: Mapped[str] = mapped_column(String(20), default="advisory")
    # 干预内容
    message_hint: Mapped[str | None] = mapped_column(Text)
    target_agent_id: Mapped[str | None] = mapped_column(String(64))
    reason: Mapped[str | None] = mapped_column(Text)
    # 效果追踪
    was_executed: Mapped[bool] = mapped_column(default=False)
    effectiveness_score: Mapped[float | None] = mapped_column(Float)
    # 触发时的世界状态快照
    trigger_subject_alert_score: Mapped[float] = mapped_column(Float, default=0.0)
    trigger_continuity_risk: Mapped[str] = mapped_column(String(20), default="stable")
    # 冷却信息
    cooldown_ticks: Mapped[int] = mapped_column(Integer, default=3)
    cooldown_until_tick: Mapped[int | None] = mapped_column(Integer)
    # 元数据
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DirectorDirective(Base):
    """导演向角色智能体下发的可跟踪控制指令。"""

    __tablename__ = "director_directives"
    __table_args__ = (
        Index("ix_director_directives_run_status", "run_id", "status"),
        Index("ix_director_directives_run_agent", "run_id", "target_agent_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("simulation_runs.id", ondelete="CASCADE"), nullable=False
    )
    target_agent_id: Mapped[str] = mapped_column(
        ForeignKey("agents.id", ondelete="CASCADE"), nullable=False
    )
    subject_agent_id: Mapped[str | None] = mapped_column(
        ForeignKey("agents.id", ondelete="SET NULL"), nullable=True
    )
    objective: Mapped[str] = mapped_column(String(100), nullable=False)
    mode: Mapped[str] = mapped_column(String(20), nullable=False)
    priority: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    issued_tick: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at_tick: Mapped[int] = mapped_column(Integer, nullable=False)
    completed_tick: Mapped[int | None] = mapped_column(Integer)
    location_id: Mapped[str | None] = mapped_column(String(64))
    message_hint: Mapped[str | None] = mapped_column(Text)
    constraints_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    completion_criteria_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    source: Mapped[str] = mapped_column(String(20), default="auto")
    source_memory_id: Mapped[str | None] = mapped_column(
        ForeignKey("director_memories.id", ondelete="SET NULL")
    )
    disposition: Mapped[str | None] = mapped_column(String(20))
    failure_reason: Mapped[str | None] = mapped_column(String(100))
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    last_attempt_tick: Mapped[int | None] = mapped_column(Integer)
    last_progress_tick: Mapped[int | None] = mapped_column(Integer)
    last_result_action_type: Mapped[str | None] = mapped_column(String(50))
    last_result_target_agent_id: Mapped[str | None] = mapped_column(String(64))
    replaced_by_directive_id: Mapped[str | None] = mapped_column(
        ForeignKey("director_directives.id", ondelete="SET NULL")
    )
    effect_status: Mapped[str] = mapped_column(String(20), default="pending")
    effectiveness_score: Mapped[float | None] = mapped_column(Float)
    evaluated_tick: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
