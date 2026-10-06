"""Tests for market settlement in the tick transaction (Economy Phase 1 M2).

Covers: purchase settlement (ledger transfer buyer -> seller, ownership,
listing row), list/cancel row writes, home anchor + housing_security
derivation, chain rollback, seed assets from world.yml, and the market API.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.sim.action_resolver import ActionResult
from app.sim.persistence import PersistenceManager
from app.sim.runner import TickResult
from app.sim.world import AgentState, WorldState
from app.store.models import (
    Agent,
    AgentEconomicState,
    Asset,
    LedgerEntry,
    Location,
    MarketListing,
    SimulationRun,
)
from app.store.repositories import LedgerEntryRepository
from tests.factories import make_agent, make_run

RUN_ID = "run-market-1"
ASSET_ID = "asset-market-house"
LISTING_ID = "listing-market-1"
PRICE_CENTS = 120000


async def _seed_market_run(db_session) -> tuple[Agent, Agent]:
    run = SimulationRun(id=RUN_ID, name="market", status="running", current_tick=0, tick_minutes=5)
    beach = Location(
        id="loc-beach", run_id=RUN_ID, name="Beach Lot", location_type="home", capacity=4
    )
    home = Location(id="loc-home", run_id=RUN_ID, name="Home", location_type="home", capacity=4)
    alice = make_agent(
        "alice-market",
        run_id=RUN_ID,
        location_id=home.id,
        name="Alice",
        profile={"world_role": "cast", "agent_config_id": "alice"},
        status={},
    )
    alice.home_location_id = beach.id
    bob = make_agent(
        "bob-market",
        run_id=RUN_ID,
        location_id=home.id,
        name="Bob",
        profile={"world_role": "cast", "agent_config_id": "bob"},
        status={},
    )
    bob.home_location_id = home.id
    db_session.add_all(
        [
            run,
            beach,
            home,
            alice,
            bob,
            AgentEconomicState(
                id="econ-alice-market",
                run_id=RUN_ID,
                agent_id=alice.id,
                cash_cents=10000,
                employment_status="stable",
                food_security=1.0,
                housing_security=1.0,
            ),
            AgentEconomicState(
                id="econ-bob-market",
                run_id=RUN_ID,
                agent_id=bob.id,
                cash_cents=200000,
                employment_status="stable",
                food_security=1.0,
                housing_security=1.0,
            ),
            Asset(
                id=ASSET_ID,
                run_id=RUN_ID,
                kind="house",
                name="Seaside House",
                owner_agent_id=alice.id,
                location_id=beach.id,
                attributes_json={},
                acquired_tick=0,
                acquisition_reason="seed",
            ),
            MarketListing(
                id=LISTING_ID,
                run_id=RUN_ID,
                asset_id=ASSET_ID,
                seller_agent_id=alice.id,
                asking_price_cents=PRICE_CENTS,
                status="open",
                created_tick=1,
            ),
        ]
    )
    await db_session.commit()
    return alice, bob


def _buy_result(alice_id: str, bob_id: str) -> TickResult:
    return TickResult(
        tick_no=2,
        world_time=datetime(2026, 10, 6, 9, 5, tzinfo=UTC).isoformat(),
        tick_delta=1,
        accepted=[
            ActionResult(
                accepted=True,
                action_type="buy_listing",
                reason="accepted",
                event_payload={
                    "agent_id": bob_id,
                    "listing_id": LISTING_ID,
                    "asset_id": ASSET_ID,
                    "asset_kind": "house",
                    "asset_location_id": "loc-beach",
                    "seller_agent_id": alice_id,
                    "price_cents": PRICE_CENTS,
                },
            )
        ],
        rejected=[],
    )


def _world(run_id: str, alice_id: str, bob_id: str) -> WorldState:
    return WorldState(
        current_time=datetime(2026, 10, 6, 9, 0, tzinfo=UTC),
        current_tick=1,
        world_effects={"run_id": run_id},
        agents={
            alice_id: AgentState(id=alice_id, name="Alice", location_id="loc-home", status={}),
            bob_id: AgentState(id=bob_id, name="Bob", location_id="loc-home", status={}),
        },
        locations={},
    )


@pytest.mark.asyncio
async def test_buy_settlement_moves_funds_and_ownership(db_session):
    alice, bob = await _seed_market_run(db_session)
    manager = PersistenceManager(db_session)

    await manager.persist_tick_results(
        RUN_ID, _buy_result(alice.id, bob.id), _world(RUN_ID, alice.id, bob.id), new_tick=2
    )
    await db_session.commit()

    ledger_repo = LedgerEntryRepository(db_session)
    purchases = await ledger_repo.list_for_account(RUN_ID, f"agent:{bob.id}")
    purchase_entries = [entry for entry in purchases if entry.reason == "purchase"]
    assert len(purchase_entries) == 1
    entry = purchase_entries[0]
    assert entry.from_account == f"agent:{bob.id}"
    assert entry.to_account == f"agent:{alice.id}"
    assert entry.amount_cents == PRICE_CENTS
    assert entry.ref_type == "listing"
    assert entry.ref_id == LISTING_ID

    asset = await db_session.get(Asset, ASSET_ID)
    assert asset.owner_agent_id == bob.id
    assert asset.acquisition_reason == "purchase"
    assert asset.acquired_tick == 2

    listing = await db_session.get(MarketListing, LISTING_ID)
    assert listing.status == "sold"
    assert listing.buyer_agent_id == bob.id
    assert listing.sold_price_cents == PRICE_CENTS
    assert listing.sold_tick == 2

    # Conservation: projections equal starting balance + ledger net (rows were
    # pre-provisioned, so seed capital is not part of the ledger here).
    bob_net = await ledger_repo.net_for_account(RUN_ID, f"agent:{bob.id}")
    alice_net = await ledger_repo.net_for_account(RUN_ID, f"agent:{alice.id}")
    bob_state = await db_session.get(AgentEconomicState, "econ-bob-market")
    alice_state = await db_session.get(AgentEconomicState, "econ-alice-market")
    assert bob_state.cash_cents == 200000 + bob_net
    assert alice_state.cash_cents == 10000 + alice_net
    assert bob_net + alice_net + await ledger_repo.net_for_account(RUN_ID, "system:external") == 0


@pytest.mark.asyncio
async def test_house_purchase_moves_home_anchor_and_housing_security(db_session):
    alice, bob = await _seed_market_run(db_session)
    manager = PersistenceManager(db_session)

    await manager.persist_tick_results(
        RUN_ID, _buy_result(alice.id, bob.id), _world(RUN_ID, alice.id, bob.id), new_tick=2
    )
    await db_session.commit()

    refreshed_bob = await db_session.get(Agent, bob.id)
    refreshed_alice = await db_session.get(Agent, alice.id)
    bob_state = await db_session.get(AgentEconomicState, "econ-bob-market")
    alice_state = await db_session.get(AgentEconomicState, "econ-alice-market")

    # Buyer moves in: home anchor becomes the purchased location, security full.
    assert refreshed_bob.home_location_id == "loc-beach"
    assert bob_state.housing_security == 1.0
    # Seller no longer owns the home she was living in: security degrades (rental deferred).
    assert refreshed_alice.home_location_id == "loc-beach"
    assert alice_state.housing_security == 0.5


@pytest.mark.asyncio
async def test_list_and_cancel_settlement_writes_listing_rows(db_session):
    alice, bob = await _seed_market_run(db_session)
    manager = PersistenceManager(db_session)
    list_result = TickResult(
        tick_no=2,
        world_time=datetime(2026, 10, 6, 9, 5, tzinfo=UTC).isoformat(),
        tick_delta=1,
        accepted=[
            ActionResult(
                accepted=True,
                action_type="list_asset",
                reason="accepted",
                event_payload={
                    "agent_id": alice.id,
                    "asset_id": "asset-market-car",
                    "asset_kind": "car",
                    "listing_id": "listing-car-1",
                    "asking_price_cents": 5000,
                },
            )
        ],
        rejected=[],
    )
    db_session.add(
        Asset(
            id="asset-market-car",
            run_id=RUN_ID,
            kind="car",
            name="Sedan",
            owner_agent_id=alice.id,
            attributes_json={"speed_bonus": 1.0},
        )
    )
    await db_session.commit()

    await manager.persist_tick_results(
        RUN_ID, list_result, _world(RUN_ID, alice.id, bob.id), new_tick=2
    )
    await db_session.commit()
    created = await db_session.get(MarketListing, "listing-car-1")
    assert created is not None
    assert created.status == "open"
    assert created.asking_price_cents == 5000

    cancel_result = TickResult(
        tick_no=3,
        world_time=datetime(2026, 10, 6, 9, 10, tzinfo=UTC).isoformat(),
        tick_delta=1,
        accepted=[
            ActionResult(
                accepted=True,
                action_type="cancel_listing",
                reason="accepted",
                event_payload={
                    "agent_id": alice.id,
                    "listing_id": "listing-car-1",
                    "asset_id": "asset-market-car",
                },
            )
        ],
        rejected=[],
    )
    await manager.persist_tick_results(
        RUN_ID, cancel_result, _world(RUN_ID, alice.id, bob.id), new_tick=3
    )
    await db_session.commit()
    await db_session.refresh(created)
    assert created.status == "cancelled"


@pytest.mark.asyncio
async def test_market_settlement_rolls_back_with_tick_chain(db_session):
    alice, bob = await _seed_market_run(db_session)
    alice_id = alice.id
    bob_id = bob.id
    manager = PersistenceManager(db_session)

    async def fail_memories(*_args, **_kwargs):
        raise RuntimeError("memory write failed")

    manager.persist_tick_memories = fail_memories

    with pytest.raises(RuntimeError, match="memory write failed"):
        await manager.persist_tick_results(
            RUN_ID, _buy_result(alice_id, bob_id), _world(RUN_ID, alice_id, bob_id), new_tick=2
        )
    await db_session.rollback()

    asset = (await db_session.execute(select(Asset).where(Asset.id == ASSET_ID))).scalars().first()
    listing = (
        (await db_session.execute(select(MarketListing).where(MarketListing.id == LISTING_ID)))
        .scalars()
        .first()
    )
    entries = (
        (
            await db_session.execute(
                select(LedgerEntry).where(
                    LedgerEntry.run_id == RUN_ID, LedgerEntry.reason == "purchase"
                )
            )
        )
        .scalars()
        .all()
    )
    assert asset is not None and asset.owner_agent_id == alice_id
    assert listing is not None and listing.status == "open"
    assert entries == []


@pytest.mark.asyncio
async def test_market_api_returns_assets_and_listings(client, db_session):
    alice, bob = await _seed_market_run(db_session)

    response = await client.get(f"/api/runs/{RUN_ID}/market")

    assert response.status_code == 200
    body = response.json()
    assert body["run_id"] == RUN_ID
    assert [item["id"] for item in body["assets"]] == [ASSET_ID]
    assert body["assets"][0]["owner_agent_id"] == alice.id
    assert body["assets"][0]["kind"] == "house"
    assert [item["id"] for item in body["listings"]] == [LISTING_ID]
    assert body["listings"][0]["asking_price"] == 1200.0
    assert body["listings"][0]["status"] == "open"


@pytest.mark.asyncio
async def test_seed_creates_assets_from_world_config(
    db_session, tmp_path, monkeypatch: pytest.MonkeyPatch
):
    from app.scenario.factory import create_scenario
    from app.store.repositories import AssetRepository

    from .helpers import configure_project_root, write_hero_bundle

    write_hero_bundle(
        tmp_path,
        "alt_world_assets",
        scenario_lines=[
            "id: alt_world_assets",
            "name: Alt World Assets",
            "version: 1",
            "adapter: bundle_world",
            "semantics:",
            "  subject_role: protagonist",
            "  alert_metric: anomaly_score",
        ],
        world_lines=[
            "locations:",
            "  - id_suffix: library",
            "    name: 静水图书馆",
            "    location_type: library",
            "    capacity: 4",
            "    x: 5",
            "    y: 6",
            "    attributes:",
            "      kind: quiet",
            "location_id_map:",
            "  apartment: library",
            "occupation_names:",
            "  resident: 住户",
            "assets:",
            "  - id_suffix: cottage",
            "    kind: house",
            "    name: 林间小屋",
            "    location: apartment",
            "    owner: hero",
            "  - id_suffix: bicycle",
            "    kind: car",
            "    name: 旧自行车",
            "    attributes:",
            "      speed_bonus: 0.5",
        ],
        agent_lines=[
            "id: hero",
            "name: Hero",
            "world_role: protagonist",
            "occupation: resident",
            "home: apartment",
        ],
        bio="Alt bundle hero",
    )
    configure_project_root(tmp_path, monkeypatch)

    run = make_run(
        "run-alt-world-assets", name="alt-world-assets", scenario_type="alt_world_assets"
    )
    db_session.add(run)
    await db_session.commit()

    scenario = create_scenario("alt_world_assets", db_session)
    await scenario.seed_demo_run(run)

    assets = await AssetRepository(db_session).list_for_run(run.id)
    by_suffix = {asset.id.removeprefix(f"{run.id}-"): asset for asset in assets}
    assert set(by_suffix) == {"cottage", "bicycle"}

    cottage = by_suffix["cottage"]
    assert cottage.kind == "house"
    assert cottage.owner_agent_id == f"{run.id}-hero"
    assert cottage.location_id == f"{run.id}-library"
    assert cottage.acquisition_reason == "seed"

    bicycle = by_suffix["bicycle"]
    assert bicycle.owner_agent_id is None
    assert bicycle.attributes_json == {"speed_bonus": 0.5}
