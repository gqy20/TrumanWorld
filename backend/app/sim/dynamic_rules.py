"""Transactional lifecycle for per-run dynamic rule overlays.

This module deliberately stops before runtime rule evaluation. It owns the M1
data contract, validation and audit trail. Scenario bundle rules remain the
immutable baseline and are never modified here.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.logging import get_logger
from app.store.models import Agent, RuleDecisionLog, RuleOverlay, RuleProposal, SimulationRun

logger = get_logger(__name__)

ALLOWED_RULE_TEMPLATES = frozenset(
    {
        "location_shutdown",
        "power_outage",
        "action_restriction",
    }
)
ALLOWED_RISK_LEVELS = frozenset({"low", "medium", "high"})
ALLOWED_REVIEWER_TYPES = frozenset({"director", "director_auto", "human", "system"})
ALLOWED_SCOPE_KEYS = frozenset({"agent_id", "location_id", "role", "action_type"})
MAX_OVERLAY_TTL_TICKS = 288  # 24 hours at the default five-minute tick
MAX_OVERLAY_PRIORITY = 1000
MAX_AUTO_REVIEW_TICKS = 12


class DynamicRuleError(ValueError):
    """Raised when a dynamic rule lifecycle operation violates its contract."""


def validate_rule_spec(
    *,
    template_id: str,
    parameters: dict[str, Any] | None,
    scope: dict[str, Any] | None,
    start_tick: int,
    end_tick: int | None,
    priority: int,
    risk_level: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate and normalize a whitelisted overlay specification."""
    if template_id not in ALLOWED_RULE_TEMPLATES:
        raise DynamicRuleError(f"unsupported dynamic rule template: {template_id}")
    if risk_level not in ALLOWED_RISK_LEVELS:
        raise DynamicRuleError(f"unsupported risk level: {risk_level}")
    if not isinstance(start_tick, int) or start_tick < 0:
        raise DynamicRuleError("start_tick must be a non-negative integer")
    if end_tick is None:
        raise DynamicRuleError("dynamic overlays require an end_tick")
    if not isinstance(end_tick, int) or end_tick <= start_tick:
        raise DynamicRuleError("end_tick must be greater than start_tick")
    if end_tick - start_tick > MAX_OVERLAY_TTL_TICKS:
        raise DynamicRuleError(f"dynamic overlay TTL exceeds {MAX_OVERLAY_TTL_TICKS} ticks")
    if not isinstance(priority, int) or not 0 <= priority <= MAX_OVERLAY_PRIORITY:
        raise DynamicRuleError(f"priority must be between 0 and {MAX_OVERLAY_PRIORITY}")

    normalized_parameters = dict(parameters or {})
    normalized_scope = dict(scope or {})
    unknown_scope_keys = set(normalized_scope) - ALLOWED_SCOPE_KEYS
    if unknown_scope_keys:
        names = ", ".join(sorted(str(key) for key in unknown_scope_keys))
        raise DynamicRuleError(f"unsupported scope keys: {names}")

    if template_id in {"location_shutdown", "power_outage"}:
        location_id = normalized_parameters.get("location_id") or normalized_scope.get(
            "location_id"
        )
        if not isinstance(location_id, str) or not location_id.strip():
            raise DynamicRuleError(f"{template_id} requires a location_id")
        normalized_parameters["location_id"] = location_id
    elif template_id == "action_restriction":
        action_type = normalized_parameters.get("action_type") or normalized_scope.get(
            "action_type"
        )
        if not isinstance(action_type, str) or not action_type.strip():
            raise DynamicRuleError("action_restriction requires an action_type")
        normalized_parameters["action_type"] = action_type

    return normalized_parameters, normalized_scope


class DynamicRuleService:
    """Manage dynamic rule proposals and overlays without owning a commit.

    Callers can compose these writes with event, governance or tick writes in a
    larger transaction. Every method flushes through repositories but leaves
    commit ownership to the caller.
    """

    def __init__(self, session: AsyncSession) -> None:
        # Import lazily because ActionResolver uses the validation helpers from
        # this module and store repository modules import ActionResolver.
        from app.store.repositories import (
            RuleDecisionLogRepository,
            RuleOverlayRepository,
            RuleProposalRepository,
        )

        self.session = session
        self.proposals = RuleProposalRepository(session)
        self.overlays = RuleOverlayRepository(session)
        self.logs = RuleDecisionLogRepository(session)
        self.rule_reviewer = None
        from app.infra.settings import get_settings

        self.auto_enabled = get_settings().dynamic_rule_auto_review_enabled
        if self.auto_enabled and get_settings().dynamic_rule_llm_review_enabled:
            from app.director.rule_reviewer import DirectorRuleReviewer

            self.rule_reviewer = DirectorRuleReviewer()

    async def create_proposal(
        self,
        *,
        run_id: str,
        created_tick: int,
        template_id: str,
        parameters: dict[str, Any] | None = None,
        scope: dict[str, Any] | None = None,
        reason: str | None = None,
        risk_level: str = "low",
        priority: int = 0,
        requested_start_tick: int | None = None,
        requested_end_tick: int | None = None,
        proposer_agent_id: str | None = None,
        source_event_id: str | None = None,
    ) -> RuleProposal:
        start_tick = created_tick if requested_start_tick is None else requested_start_tick
        end_tick = requested_end_tick
        normalized_parameters, normalized_scope = validate_rule_spec(
            template_id=template_id,
            parameters=parameters,
            scope=scope,
            start_tick=start_tick,
            end_tick=end_tick,
            priority=priority,
            risk_level=risk_level,
        )
        if proposer_agent_id is not None:
            agent = await self.session.get(Agent, proposer_agent_id)
            if agent is None or agent.run_id != run_id:
                raise DynamicRuleError("proposer_agent_id must belong to the same run")

        proposal = RuleProposal(
            id=f"rule-proposal-{uuid4().hex}",
            run_id=run_id,
            proposer_agent_id=proposer_agent_id,
            source_event_id=source_event_id,
            template_id=template_id,
            parameters=normalized_parameters,
            scope=normalized_scope,
            reason=reason,
            risk_level=risk_level,
            priority=priority,
            status="draft",
            requested_start_tick=start_tick,
            requested_end_tick=end_tick,
            created_tick=created_tick,
        )
        return await self.proposals.add_no_commit(proposal)

    async def submit_for_review(self, proposal_id: str, *, tick_no: int) -> RuleProposal:
        proposal = await self._require_proposal(proposal_id)
        if proposal.status != "draft":
            raise DynamicRuleError(f"proposal cannot be submitted from status {proposal.status}")
        proposal.status = "pending_review"
        await self._log(
            run_id=proposal.run_id,
            proposal_id=proposal.id,
            tick_no=tick_no,
            decision="submitted",
            actor_type="system",
            reason="proposal_submitted_for_review",
        )
        await self.session.flush()
        return proposal

    async def review_proposal(
        self,
        proposal_id: str,
        *,
        decision: str,
        reviewer_type: str,
        reviewer_id: str | None,
        tick_no: int,
        reason: str | None = None,
    ) -> tuple[RuleProposal, RuleOverlay | None]:
        proposal = await self._require_proposal(proposal_id)
        if proposal.status != "pending_review":
            raise DynamicRuleError(f"proposal cannot be reviewed from status {proposal.status}")
        if decision not in {"approved", "rejected"}:
            raise DynamicRuleError("decision must be approved or rejected")
        if reviewer_type not in ALLOWED_REVIEWER_TYPES:
            raise DynamicRuleError(f"unsupported reviewer type: {reviewer_type}")

        if (
            reviewer_type in {"director_auto", "system"}
            and decision == "approved"
            and (
                not self.auto_enabled
                or self.rule_reviewer is None
                or proposal.risk_level != "low"
                or not proposal.requested_end_tick
                or proposal.requested_end_tick - proposal.requested_start_tick
                > MAX_AUTO_REVIEW_TICKS
            )
        ):
            raise DynamicRuleError("proposal requires explicit review")
        proposal.reviewed_tick = tick_no
        proposal.reviewed_by_type = reviewer_type
        proposal.reviewed_by_id = reviewer_id
        proposal.review_reason = reason
        if decision == "rejected":
            proposal.status = "rejected"
            await self._log(
                run_id=proposal.run_id,
                proposal_id=proposal.id,
                tick_no=tick_no,
                decision="rejected",
                actor_type=reviewer_type,
                actor_id=reviewer_id,
                reason=reason,
            )
            await self.session.flush()
            return proposal, None

        start_tick = max(proposal.requested_start_tick, tick_no)
        end_tick = proposal.requested_end_tick
        if end_tick is None or end_tick <= start_tick:
            raise DynamicRuleError("approved overlay would already be expired")
        proposal.status = "approved"
        overlay = RuleOverlay(
            id=f"rule-overlay-{uuid4().hex}",
            run_id=proposal.run_id,
            proposal_id=proposal.id,
            source_event_id=proposal.source_event_id,
            template_id=proposal.template_id,
            parameters=dict(proposal.parameters or {}),
            scope=dict(proposal.scope or {}),
            status="approved",
            risk_level=proposal.risk_level,
            priority=proposal.priority,
            start_tick=start_tick,
            end_tick=end_tick,
            approved_by_type=reviewer_type,
            approved_by_id=reviewer_id,
        )
        await self.overlays.add_no_commit(overlay)
        await self._log(
            run_id=proposal.run_id,
            proposal_id=proposal.id,
            overlay_id=overlay.id,
            tick_no=tick_no,
            decision="approved",
            actor_type=reviewer_type,
            actor_id=reviewer_id,
            reason=reason,
        )
        return proposal, overlay

    async def activate_overlay(self, overlay_id: str, *, tick_no: int) -> RuleOverlay:
        overlay = await self._require_overlay(overlay_id)
        if overlay.status != "approved":
            raise DynamicRuleError(f"overlay cannot be activated from status {overlay.status}")
        if tick_no < overlay.start_tick:
            raise DynamicRuleError("overlay activation is before its start_tick")
        if overlay.end_tick is not None and tick_no >= overlay.end_tick:
            raise DynamicRuleError("overlay has expired before activation")
        overlay.status = "active"
        overlay.activated_tick = tick_no
        run = await self.session.get(SimulationRun, overlay.run_id)
        if run is not None:
            run.metadata_json = {
                **(run.metadata_json or {}),
                "dynamic_rules_enabled": True,
            }
        if overlay.proposal_id is not None:
            proposal = await self.proposals.get(overlay.proposal_id)
            if proposal is not None:
                proposal.status = "active"
        await self._log(
            run_id=overlay.run_id,
            proposal_id=overlay.proposal_id,
            overlay_id=overlay.id,
            tick_no=tick_no,
            decision="activated",
            actor_type="system",
            reason="overlay_activated",
        )
        await self.session.flush()
        return overlay

    async def revoke_overlay(
        self,
        overlay_id: str,
        *,
        tick_no: int,
        actor_type: str,
        actor_id: str | None = None,
        reason: str | None = None,
    ) -> RuleOverlay:
        overlay = await self._require_overlay(overlay_id)
        if overlay.status not in {"approved", "active"}:
            raise DynamicRuleError(f"overlay cannot be revoked from status {overlay.status}")
        overlay.status = "revoked"
        overlay.revoked_tick = tick_no
        overlay.revoke_reason = reason
        if overlay.proposal_id is not None:
            proposal = await self.proposals.get(overlay.proposal_id)
            if proposal is not None:
                proposal.status = "revoked"
        await self._log(
            run_id=overlay.run_id,
            proposal_id=overlay.proposal_id,
            overlay_id=overlay.id,
            tick_no=tick_no,
            decision="revoked",
            actor_type=actor_type,
            actor_id=actor_id,
            reason=reason,
        )
        await self.session.flush()
        return overlay

    async def expire_overlays(self, run_id: str, *, tick_no: int) -> list[RuleOverlay]:
        overlays = await self.overlays.list_for_run(run_id, status="active")
        expired: list[RuleOverlay] = []
        for overlay in overlays:
            if overlay.end_tick is None or overlay.end_tick > tick_no:
                continue
            overlay.status = "expired"
            if overlay.proposal_id is not None:
                proposal = await self.proposals.get(overlay.proposal_id)
                if proposal is not None:
                    proposal.status = "expired"
            await self._log(
                run_id=run_id,
                proposal_id=overlay.proposal_id,
                overlay_id=overlay.id,
                tick_no=tick_no,
                decision="expired",
                actor_type="system",
                reason="overlay_ttl_elapsed",
            )
            expired.append(overlay)
        if expired:
            await self.session.flush()
        return expired

    async def auto_review_pending(
        self,
        run_id: str,
        *,
        tick_no: int,
        max_proposals: int = 5,
    ) -> list[RuleOverlay]:
        """Only short low-risk proposals with an explicit reviewer are eligible."""
        if not self.auto_enabled or self.rule_reviewer is None or max_proposals <= 0:
            return []
        p = RuleProposal
        pending = await self.session.scalars(
            select(p)
            .where(
                p.run_id == run_id,
                p.status == "pending_review",
                p.risk_level == "low",
                p.requested_start_tick <= tick_no,
                p.requested_end_tick > tick_no,
                p.requested_end_tick - p.requested_start_tick <= MAX_AUTO_REVIEW_TICKS,
            )
            .order_by(p.created_tick, p.id)
            .limit(max_proposals)
        )
        activated: list[RuleOverlay] = []
        for proposal in pending:
            try:
                review = await self.rule_reviewer.review(proposal)
            except Exception as exc:
                logger.warning("Rule review unavailable: %s", type(exc).__name__)
                continue
            if (
                not isinstance(review, dict)
                or review.get("decision") not in ("approve", "reject")
                or not isinstance(review.get("reason"), str)
                or not review["reason"].strip()
            ):
                continue
            decision = "approved" if review["decision"] == "approve" else "rejected"
            _reviewed, overlay = await self.review_proposal(
                proposal.id,
                decision=decision,
                reviewer_type="director_auto",
                reviewer_id="director:auto",
                tick_no=tick_no,
                reason=review.get("reason"),
            )
            if decision == "rejected" or overlay is None:
                logger.info(
                    "dynamic_rule_review_applied",
                    extra={
                        "event": "dynamic_rule_review_applied",
                        "run_id": run_id,
                        "proposal_id": proposal.id,
                        "template_id": proposal.template_id,
                        "decision": decision,
                        "overlay_id": None,
                        "tick_no": tick_no,
                    },
                )
                continue
            activated_overlay = await self.activate_overlay(overlay.id, tick_no=tick_no)
            activated.append(activated_overlay)
            logger.info(
                "dynamic_rule_review_applied",
                extra={
                    "event": "dynamic_rule_review_applied",
                    "run_id": run_id,
                    "proposal_id": proposal.id,
                    "template_id": proposal.template_id,
                    "decision": decision,
                    "overlay_id": activated_overlay.id,
                    "tick_no": tick_no,
                },
            )
        run = await self.session.get(SimulationRun, run_id)
        if run is not None:
            remaining = await self.proposals.list_for_run(
                run_id,
                status="pending_review",
                limit=1,
            )
            run.metadata_json = {
                **(run.metadata_json or {}),
                "dynamic_rule_proposals_pending": bool(remaining),
            }
            await self.session.flush()
        return activated

    async def _require_proposal(self, proposal_id: str) -> RuleProposal:
        proposal = await self.proposals.get(proposal_id)
        if proposal is None:
            raise DynamicRuleError(f"rule proposal not found: {proposal_id}")
        return proposal

    async def _require_overlay(self, overlay_id: str) -> RuleOverlay:
        overlay = await self.overlays.get(overlay_id)
        if overlay is None:
            raise DynamicRuleError(f"rule overlay not found: {overlay_id}")
        return overlay

    async def _log(
        self,
        *,
        run_id: str,
        tick_no: int,
        decision: str,
        actor_type: str,
        proposal_id: str | None = None,
        overlay_id: str | None = None,
        actor_id: str | None = None,
        reason: str | None = None,
    ) -> RuleDecisionLog:
        return await self.logs.add_no_commit(
            RuleDecisionLog(
                id=f"rule-decision-{uuid4().hex}",
                run_id=run_id,
                proposal_id=proposal_id,
                overlay_id=overlay_id,
                tick_no=tick_no,
                decision=decision,
                actor_type=actor_type,
                actor_id=actor_id,
                reason=reason,
            )
        )
