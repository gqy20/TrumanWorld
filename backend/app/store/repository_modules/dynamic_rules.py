from __future__ import annotations

# ruff: noqa: F403,F405
from app.store.repository_modules._common import *


class RuleProposalRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_no_commit(self, proposal: RuleProposal) -> RuleProposal:
        self.session.add(proposal)
        await self.session.flush()
        return proposal

    async def get(self, proposal_id: str) -> RuleProposal | None:
        return await self.session.get(RuleProposal, proposal_id)

    async def list_for_run(
        self,
        run_id: str,
        *,
        status: str | None = None,
        proposer_agent_id: str | None = None,
        limit: int = 100,
    ) -> Sequence[RuleProposal]:
        stmt = select(RuleProposal).where(RuleProposal.run_id == run_id)
        if status is not None:
            stmt = stmt.where(RuleProposal.status == status)
        if proposer_agent_id is not None:
            stmt = stmt.where(RuleProposal.proposer_agent_id == proposer_agent_id)
        result = await self.session.execute(
            stmt.order_by(RuleProposal.created_tick.desc(), RuleProposal.created_at.desc()).limit(
                limit
            )
        )
        return result.scalars().all()


class RuleOverlayRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_no_commit(self, overlay: RuleOverlay) -> RuleOverlay:
        self.session.add(overlay)
        await self.session.flush()
        return overlay

    async def get(self, overlay_id: str) -> RuleOverlay | None:
        return await self.session.get(RuleOverlay, overlay_id)

    async def list_for_run(
        self,
        run_id: str,
        *,
        status: str | None = None,
        limit: int = 200,
    ) -> Sequence[RuleOverlay]:
        stmt = select(RuleOverlay).where(RuleOverlay.run_id == run_id)
        if status is not None:
            stmt = stmt.where(RuleOverlay.status == status)
        result = await self.session.execute(
            stmt.order_by(RuleOverlay.start_tick.desc(), RuleOverlay.created_at.desc()).limit(limit)
        )
        return result.scalars().all()

    async def list_active(self, run_id: str, tick_no: int) -> Sequence[RuleOverlay]:
        """Return overlays active at ``tick_no`` without changing their status."""
        stmt = select(RuleOverlay).where(
            RuleOverlay.run_id == run_id,
            RuleOverlay.status == "active",
            RuleOverlay.start_tick <= tick_no,
            or_(RuleOverlay.end_tick.is_(None), RuleOverlay.end_tick > tick_no),
        )
        result = await self.session.execute(
            stmt.order_by(RuleOverlay.priority.desc(), RuleOverlay.created_at.asc())
        )
        return result.scalars().all()


class RuleDecisionLogRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_no_commit(self, log: RuleDecisionLog) -> RuleDecisionLog:
        self.session.add(log)
        await self.session.flush()
        return log

    async def list_for_run(
        self,
        run_id: str,
        *,
        proposal_id: str | None = None,
        overlay_id: str | None = None,
        limit: int = 200,
    ) -> Sequence[RuleDecisionLog]:
        stmt = select(RuleDecisionLog).where(RuleDecisionLog.run_id == run_id)
        if proposal_id is not None:
            stmt = stmt.where(RuleDecisionLog.proposal_id == proposal_id)
        if overlay_id is not None:
            stmt = stmt.where(RuleDecisionLog.overlay_id == overlay_id)
        result = await self.session.execute(
            stmt.order_by(RuleDecisionLog.tick_no.desc(), RuleDecisionLog.created_at.desc()).limit(
                limit
            )
        )
        return result.scalars().all()
