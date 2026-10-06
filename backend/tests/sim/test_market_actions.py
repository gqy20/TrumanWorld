"""Tests for market actions at resolver level (Economy Phase 1 M2).

Covers: list/cancel/buy validation (all checks code-side), in-memory
settlement semantics (first-come-first-served within a tick), car speed
bonus, and market_summary context injection.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from app.sim.action_resolver import ActionIntent, ActionResolver
from app.sim.runtime_context_utils import build_agent_world_context
from app.sim.world import (
    AgentState,
    AssetState,
    ListingState,
    LocationState,
    WorldState,
)

BEACH_HOUSE = "asset-beach-house"
ALICE_CAR = "asset-alice-car"


def _market_world(balances: dict[str, int] | None = None) -> WorldState:
    locations = {
        "home": LocationState(id="home", name="Home", location_type="home"),
        "beach": LocationState(id="beach", name="Beach Lot", location_type="home"),
    }
    agents = {
        "alice": AgentState(id="alice", name="Alice", location_id="home", status={}),
        "bob": AgentState(id="bob", name="Bob", location_id="home", status={}),
        "carol": AgentState(id="carol", name="Carol", location_id="home", status={}),
    }
    assets = {
        BEACH_HOUSE: AssetState(
            id=BEACH_HOUSE,
            kind="house",
            name="Seaside House",
            owner_agent_id="alice",
            location_id="beach",
        ),
        ALICE_CAR: AssetState(
            id=ALICE_CAR,
            kind="car",
            name="Sedan",
            owner_agent_id="alice",
            attributes={"speed_bonus": 2.0},
        ),
    }
    return WorldState(
        current_time=datetime(2026, 10, 6, 9, 0),
        current_tick=10,
        locations=locations,
        agents=agents,
        assets=assets,
        market_listings={},
        economic_balances=(
            balances if balances is not None else {"alice": 10000, "bob": 50000, "carol": 50000}
        ),
    )


def _resolve(world: WorldState, agent_id: str, action: str, payload: dict):
    resolver = ActionResolver()
    resolver.reset_tick()
    return resolver.resolve(
        world,
        ActionIntent(agent_id=agent_id, action_type=action, payload=payload),
    )


def _open_listing(world: WorldState, listing_id: str = "listing-1", price_cents: int = 20000):
    world.market_listings[listing_id] = ListingState(
        id=listing_id,
        asset_id=BEACH_HOUSE,
        seller_agent_id="alice",
        asking_price_cents=price_cents,
        status="open",
        created_tick=9,
    )


class TestListAsset:
    def test_owner_can_list_with_price_in_cents(self):
        world = _market_world()
        result = _resolve(
            world, "alice", "list_asset", {"asset_id": BEACH_HOUSE, "asking_price": 200.0}
        )

        assert result.accepted
        assert result.action_type == "list_asset"
        payload = result.event_payload
        assert payload["asset_id"] == BEACH_HOUSE
        assert payload["asking_price_cents"] == 20000
        assert payload["seller_agent_id"] == "alice"
        listing_id = payload["listing_id"]
        listing = world.market_listings[listing_id]
        assert listing.status == "open"
        assert listing.asking_price_cents == 20000

    def test_non_owner_rejected(self):
        world = _market_world()
        result = _resolve(
            world, "bob", "list_asset", {"asset_id": BEACH_HOUSE, "asking_price": 200.0}
        )

        assert not result.accepted
        assert result.reason == "not_asset_owner"

    def test_missing_asset_rejected(self):
        world = _market_world()
        result = _resolve(world, "alice", "list_asset", {"asset_id": "nope", "asking_price": 200.0})

        assert not result.accepted
        assert result.reason == "asset_not_found"

    def test_duplicate_open_listing_rejected(self):
        world = _market_world()
        _open_listing(world)
        result = _resolve(
            world, "alice", "list_asset", {"asset_id": BEACH_HOUSE, "asking_price": 300.0}
        )

        assert not result.accepted
        assert result.reason == "listing_exists"

    @pytest.mark.parametrize("price", [0, -5, "abc", None])
    def test_invalid_price_rejected(self, price):
        world = _market_world()
        result = _resolve(
            world, "alice", "list_asset", {"asset_id": BEACH_HOUSE, "asking_price": price}
        )

        assert not result.accepted
        assert result.reason == "invalid_price"


class TestCancelListing:
    def test_seller_cancels_open_listing(self):
        world = _market_world()
        _open_listing(world)
        result = _resolve(world, "alice", "cancel_listing", {"listing_id": "listing-1"})

        assert result.accepted
        assert world.market_listings["listing-1"].status == "cancelled"

    def test_non_seller_rejected(self):
        world = _market_world()
        _open_listing(world)
        result = _resolve(world, "bob", "cancel_listing", {"listing_id": "listing-1"})

        assert not result.accepted
        assert result.reason == "not_seller"

    def test_sold_listing_cannot_cancel(self):
        world = _market_world()
        _open_listing(world)
        world.market_listings["listing-1"].status = "sold"
        result = _resolve(world, "alice", "cancel_listing", {"listing_id": "listing-1"})

        assert not result.accepted
        assert result.reason == "listing_not_open"

    def test_missing_listing_rejected(self):
        world = _market_world()
        result = _resolve(world, "alice", "cancel_listing", {"listing_id": "nope"})

        assert not result.accepted
        assert result.reason == "listing_not_found"


class TestBuyListing:
    def test_buy_transfers_ownership_and_balances_in_memory(self):
        world = _market_world()
        _open_listing(world, price_cents=20000)
        result = _resolve(world, "bob", "buy_listing", {"listing_id": "listing-1"})

        assert result.accepted
        payload = result.event_payload
        assert payload["listing_id"] == "listing-1"
        assert payload["asset_id"] == BEACH_HOUSE
        assert payload["seller_agent_id"] == "alice"
        assert payload["price_cents"] == 20000
        assert payload["asset_kind"] == "house"
        assert payload["asset_location_id"] == "beach"

        listing = world.market_listings["listing-1"]
        assert listing.status == "sold"
        assert listing.buyer_agent_id == "bob"
        assert listing.sold_price_cents == 20000
        assert world.assets[BEACH_HOUSE].owner_agent_id == "bob"
        assert world.economic_balances["bob"] == 30000
        assert world.economic_balances["alice"] == 30000

    def test_own_listing_rejected(self):
        world = _market_world()
        _open_listing(world)
        result = _resolve(world, "alice", "buy_listing", {"listing_id": "listing-1"})

        assert not result.accepted
        assert result.reason == "cannot_buy_own_listing"

    def test_insufficient_funds_rejected(self):
        world = _market_world(balances={"alice": 10000, "bob": 19999, "carol": 50000})
        _open_listing(world, price_cents=20000)
        result = _resolve(world, "bob", "buy_listing", {"listing_id": "listing-1"})

        assert not result.accepted
        assert result.reason == "insufficient_funds"
        assert world.market_listings["listing-1"].status == "open"
        assert world.assets[BEACH_HOUSE].owner_agent_id == "alice"

    def test_closed_listing_rejected(self):
        world = _market_world()
        _open_listing(world)
        world.market_listings["listing-1"].status = "cancelled"
        result = _resolve(world, "bob", "buy_listing", {"listing_id": "listing-1"})

        assert not result.accepted
        assert result.reason == "listing_not_open"

    def test_same_tick_double_buy_first_wins(self):
        world = _market_world()
        _open_listing(world, price_cents=20000)
        resolver = ActionResolver()
        resolver.reset_tick()
        first = resolver.resolve(
            world,
            ActionIntent(
                agent_id="bob", action_type="buy_listing", payload={"listing_id": "listing-1"}
            ),
        )
        second = resolver.resolve(
            world,
            ActionIntent(
                agent_id="carol", action_type="buy_listing", payload={"listing_id": "listing-1"}
            ),
        )

        assert first.accepted
        assert not second.accepted
        assert second.reason == "listing_not_open"
        assert world.assets[BEACH_HOUSE].owner_agent_id == "bob"


class TestCarSpeed:
    def test_car_owner_moves_faster(self):
        world = _market_world()
        movement = world.start_agent_movement("alice", "beach")

        assert movement.speed == pytest.approx(1.5 * 3.0)

    def test_agent_without_car_keeps_base_speed(self):
        world = _market_world()
        movement = world.start_agent_movement("bob", "beach")

        assert movement.speed == pytest.approx(1.5)


class TestMarketSummaryContext:
    def _context(self, world: WorldState, agent_id: str) -> dict:
        return build_agent_world_context(
            agent_id=agent_id,
            world=world,
            current_goal=None,
            current_location_id="home",
            home_location_id="home",
            nearby_agent_id=None,
            current_status={},
        )

    def test_summary_lists_assets_listings_and_cash(self):
        world = _market_world()
        _open_listing(world, price_cents=20000)

        summary = self._context(world, "bob")["market_summary"]

        assert summary["my_cash"] == 500.0
        assert summary["my_assets"] == []
        assert summary["open_listings"][0]["asking_price"] == 200.0
        assert summary["open_listings"][0]["asset_kind"] == "house"
        assert summary["open_listings"][0]["seller_agent_id"] == "alice"

        alice_summary = self._context(world, "alice")["market_summary"]
        assert {item["kind"] for item in alice_summary["my_assets"]} == {"house", "car"}

    def test_summary_absent_without_market_data(self):
        world = _market_world()
        world.assets = {}
        world.market_listings = {}

        context = self._context(world, "bob")

        assert "market_summary" not in context
