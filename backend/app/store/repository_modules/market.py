from __future__ import annotations
# ruff: noqa: F403,F405

from app.store.repository_modules._common import *


class AssetRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_no_commit(self, asset: Asset) -> Asset:
        self.session.add(asset)
        await self.session.flush()
        return asset

    async def get(self, asset_id: str) -> Asset | None:
        return await self.session.get(Asset, asset_id)

    async def list_for_run(self, run_id: str, kind: str | None = None) -> Sequence[Asset]:
        stmt = select(Asset).where(Asset.run_id == run_id)
        if kind is not None:
            stmt = stmt.where(Asset.kind == kind)
        stmt = stmt.order_by(Asset.kind.asc(), Asset.name.asc())
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_owned_by(self, run_id: str, agent_id: str) -> Sequence[Asset]:
        stmt = (
            select(Asset)
            .where(Asset.run_id == run_id, Asset.owner_agent_id == agent_id)
            .order_by(Asset.kind.asc(), Asset.name.asc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()


class MarketListingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add_no_commit(self, listing: MarketListing) -> MarketListing:
        self.session.add(listing)
        await self.session.flush()
        return listing

    async def get(self, listing_id: str) -> MarketListing | None:
        return await self.session.get(MarketListing, listing_id)

    async def list_for_run(
        self, run_id: str, status: str | None = None, limit: int = 200
    ) -> Sequence[MarketListing]:
        stmt = select(MarketListing).where(MarketListing.run_id == run_id)
        if status is not None:
            stmt = stmt.where(MarketListing.status == status)
        stmt = stmt.order_by(MarketListing.created_tick.desc()).limit(limit)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_open_and_recent_sold(
        self, run_id: str, *, recent_sold_limit: int = 20
    ) -> Sequence[MarketListing]:
        """Open listings plus the most recent sold ones (market context / summary)."""
        open_stmt = (
            select(MarketListing)
            .where(MarketListing.run_id == run_id, MarketListing.status == "open")
            .order_by(MarketListing.created_tick.desc())
        )
        sold_stmt = (
            select(MarketListing)
            .where(MarketListing.run_id == run_id, MarketListing.status == "sold")
            .order_by(MarketListing.sold_tick.desc())
            .limit(recent_sold_limit)
        )
        open_rows = (await self.session.execute(open_stmt)).scalars().all()
        sold_rows = (await self.session.execute(sold_stmt)).scalars().all()
        return list(open_rows) + list(sold_rows)
