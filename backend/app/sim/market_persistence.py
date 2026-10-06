"""Market settlement inside the tick transaction (Economy Phase 1 M2).

Settles accepted market actions produced by the resolver: listing rows,
ownership transfers, and the buyer->seller ledger transfer. Runs BEFORE
economic consumption so purchases settle against the same balances the
resolver validated (settled == asking is guaranteed by ordering).

All writes are flush-only; commit belongs to the tick transaction.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.sim.economic_state_service import EconomicStateService, agent_account
from app.store.models import Agent, MarketListing
from app.store.repositories import (
    AssetRepository,
    MarketListingRepository,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.sim.runner import TickResult
    from app.sim.world import WorldState

REASON_PURCHASE = "purchase"
# 卖出自住唯一住房后的过渡值（租赁市场后置，FEATURE_ECONOMY.md §7）。
HOUSING_SECURITY_SOLD_HOME = 0.5
HOUSING_SECURITY_OWNS_HOME = 1.0


class MarketPersistence:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.asset_repo = AssetRepository(session)
        self.listing_repo = MarketListingRepository(session)
        self.economic = EconomicStateService(session)

    async def persist_tick_market_state(
        self,
        run_id: str,
        result: TickResult,
        world: WorldState,
    ) -> None:
        for item in result.accepted:
            payload = item.event_payload
            if item.action_type == "list_asset":
                await self._settle_list(run_id, result.tick_no, payload)
            elif item.action_type == "cancel_listing":
                await self._settle_cancel(payload)
            elif item.action_type == "buy_listing":
                await self._settle_buy(run_id, result.tick_no, payload, world)

    async def _settle_list(self, run_id: str, tick_no: int, payload: dict) -> None:
        listing_id = payload.get("listing_id")
        asset_id = payload.get("asset_id")
        seller_id = payload.get("seller_agent_id") or payload.get("agent_id")
        price_cents = payload.get("asking_price_cents")
        if (
            not isinstance(listing_id, str)
            or not isinstance(asset_id, str)
            or not isinstance(seller_id, str)
            or not isinstance(price_cents, int)
            or price_cents <= 0
        ):
            return
        if await self.listing_repo.get(listing_id) is not None:
            return
        await self.listing_repo.add_no_commit(
            MarketListing(
                id=listing_id,
                run_id=run_id,
                asset_id=asset_id,
                seller_agent_id=seller_id,
                asking_price_cents=price_cents,
                status="open",
                created_tick=tick_no,
            )
        )

    async def _settle_cancel(self, payload: dict) -> None:
        listing_id = payload.get("listing_id")
        if not isinstance(listing_id, str):
            return
        listing = await self.listing_repo.get(listing_id)
        if listing is None or listing.status != "open":
            return
        listing.status = "cancelled"
        await self.session.flush()

    async def _settle_buy(
        self,
        run_id: str,
        tick_no: int,
        payload: dict,
        world: WorldState,
    ) -> None:
        listing_id = payload.get("listing_id")
        asset_id = payload.get("asset_id")
        buyer_id = payload.get("agent_id")
        seller_id = payload.get("seller_agent_id")
        price_cents = payload.get("price_cents")
        if (
            not isinstance(listing_id, str)
            or not isinstance(asset_id, str)
            or not isinstance(buyer_id, str)
            or not isinstance(seller_id, str)
            or not isinstance(price_cents, int)
            or price_cents <= 0
            or buyer_id == seller_id
        ):
            return
        listing = await self.listing_repo.get(listing_id)
        asset = await self.asset_repo.get(asset_id)
        if listing is None or asset is None:
            return
        if listing.status != "open":
            # Already settled or withdrawn; the resolver arbitrates same-tick
            # races in memory, this guards cross-tick replays.
            return

        await self.economic.ensure_economic_state(world, buyer_id, tick_no, run_id)
        await self.economic.ensure_economic_state(world, seller_id, tick_no, run_id)
        settled = await self.economic.transfer_funds(
            run_id=run_id,
            tick_no=tick_no,
            from_account=agent_account(buyer_id),
            to_account=agent_account(seller_id),
            amount_cents=price_cents,
            reason=REASON_PURCHASE,
            ref_type="listing",
            ref_id=listing_id,
        )
        if settled != price_cents:
            # Balance diverged from the resolver snapshot; do not hand over
            # ownership for partial payment. Listing stays open, next tick
            # reloads in-memory state from DB and self-heals.
            return

        asset.owner_agent_id = buyer_id
        asset.acquired_tick = tick_no
        asset.acquisition_reason = REASON_PURCHASE
        listing.status = "sold"
        listing.sold_tick = tick_no
        listing.sold_price_cents = settled
        listing.buyer_agent_id = buyer_id

        if asset.kind == "house" and asset.location_id:
            await self._apply_home_anchor(run_id, buyer_id, seller_id, asset.location_id)
        await self.session.flush()

    async def _apply_home_anchor(
        self,
        run_id: str,
        buyer_id: str,
        seller_id: str,
        location_id: str,
    ) -> None:
        """Buyer moves in (home anchor + full housing security); a seller who
        just sold the home they were living in drops to the transitional value
        (rental market deferred, FEATURE_ECONOMY.md §7)."""
        buyer_state = await self.economic.econ_repo.get_for_agent(run_id, buyer_id)
        if buyer_state is not None:
            buyer_state.housing_security = HOUSING_SECURITY_OWNS_HOME
        buyer = await self.session.get(Agent, buyer_id)
        if buyer is not None:
            buyer.home_location_id = location_id
        seller = await self.session.get(Agent, seller_id)
        if seller is not None and seller.home_location_id == location_id:
            seller_state = await self.economic.econ_repo.get_for_agent(run_id, seller_id)
            if seller_state is not None:
                seller_state.housing_security = HOUSING_SECURITY_SOLD_HOME
