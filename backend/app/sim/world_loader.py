from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from app.scenario.bundle_registry import resolve_sleep_config_for_scenario
from app.scenario.embodiment_config import (
    load_embodiment_catalog_for_scenario,
    load_social_spatial_config_for_scenario,
)
from app.scenario.spatial_manifest import load_world_map_manifest_for_scenario
from app.scenario.types import scenario_agent_key
from app.sim.agent_snapshot_builder import build_agent_relationship_contexts, build_agent_snapshots
from app.sim.context import (
    load_completed_activities,
    get_run_world_effects,
    get_run_world_time,
    load_active_conversations,
)
from app.sim.economic_state_service import DEFAULT_SEED_CAPITAL_CENTS
from app.sim.location_utils import resolve_agent_location_id
from app.sim.movement import AgentMovementState
from app.sim.activity import ActivityInstance
from app.sim.town import business_snapshot
from app.sim.types import AgentDecisionSnapshot
from app.sim.world import AgentState, AssetState, ListingState, LocationState, WorldState
from app.sim.world_map import build_authoritative_world_map
from app.store.repositories import (
    AgentEconomicStateRepository,
    AgentRepository,
    AssetRepository,
    EventRepository,
    LocationRepository,
    MarketListingRepository,
    RunRepository,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.director.types import DirectorPlan
    from app.scenario.base import Scenario
    from app.store.models import Agent, SimulationRun


@dataclass
class LoadedTickData:
    run: SimulationRun
    world: WorldState
    agent_data: list[AgentDecisionSnapshot]
    agents: list[Agent]
    director_plan: DirectorPlan | None = field(default=None)


async def load_tick_data(
    *,
    session: AsyncSession,
    run_id: str,
    scenario: Scenario,
) -> LoadedTickData:
    run_repo = RunRepository(session)
    run = await run_repo.get(run_id)
    if run is None:
        msg = f"Run not found: {run_id}"
        raise ValueError(msg)

    location_repo = LocationRepository(session)
    agent_repo = AgentRepository(session)
    locations = await location_repo.list_for_run(run_id)
    agents = list(await agent_repo.list_for_run(run_id))

    location_states = {
        loc.id: LocationState(
            id=loc.id,
            name=loc.name,
            capacity=loc.capacity,
            occupants=set(),
            location_type=loc.location_type,
            x=loc.x,
            y=loc.y,
        )
        for loc in locations
    }

    agent_states: dict[str, AgentState] = {}
    for agent in agents:
        location_id = resolve_agent_location_id(
            current_location_id=agent.current_location_id,
            home_location_id=agent.home_location_id,
            location_states=location_states,
        )
        profile = agent.profile or {}
        workplace_id = profile.get("workplace_location_id")

        movement = AgentMovementState.from_dict(agent.movement)
        activity = ActivityInstance.from_dict(agent.activity)
        agent_states[agent.id] = AgentState(
            id=agent.id,
            scenario_agent_id=scenario_agent_key(profile, agent.id, run_id),
            home_location_id=agent.home_location_id,
            home_room=profile.get("home_room"),
            name=agent.name,
            location_id=location_id,
            status=agent.status or {},
            occupation=agent.occupation,
            workplace_id=workplace_id if isinstance(workplace_id, str) else None,
            movement=movement,
            activity=activity,
        )
        if movement is None and location_id in location_states:
            location_states[location_id].occupants.add(agent.id)

    await load_completed_activities(session, run, agent_states)
    agent_data, director_plan = await build_agent_snapshots(
        session=session,
        run_id=run_id,
        run=run,
        agents=agents,
        scenario=scenario,
        location_states=location_states,
        agent_states=agent_states,
    )
    relationship_contexts = await build_agent_relationship_contexts(
        session=session,
        run_id=run_id,
        agents=agents,
    )

    # Economy M2: assets / listings / balances are resolver inputs; agents
    # without an economic row yet hold the standard seed capital (the same
    # amount ensure_economic_state will credit during this tick's settlement).
    asset_rows = await AssetRepository(session).list_for_run(run_id)
    assets = {
        row.id: AssetState(
            id=row.id,
            kind=row.kind,
            name=row.name,
            owner_agent_id=row.owner_agent_id,
            location_id=row.location_id,
            attributes=dict(row.attributes_json or {}),
        )
        for row in asset_rows
    }
    listing_rows = await MarketListingRepository(session).list_open_and_recent_sold(run_id)
    market_listings = {
        row.id: ListingState(
            id=row.id,
            asset_id=row.asset_id,
            seller_agent_id=row.seller_agent_id,
            asking_price_cents=row.asking_price_cents,
            status=row.status,
            created_tick=row.created_tick,
            sold_tick=row.sold_tick,
            sold_price_cents=row.sold_price_cents,
            buyer_agent_id=row.buyer_agent_id,
        )
        for row in listing_rows
    }
    economic_balances: dict[str, int] = {}
    for row in await AgentEconomicStateRepository(session).list_for_run(run_id):
        economic_balances[row.agent_id] = row.cash_cents
    for agent in agents:
        economic_balances.setdefault(agent.id, DEFAULT_SEED_CAPITAL_CENTS)
    active_conversations = await load_active_conversations(
        event_repo=EventRepository(session),
        run_id=run_id,
        current_tick=run.current_tick or 0,
    )

    spatial_manifest = load_world_map_manifest_for_scenario(run.scenario_type)
    world = WorldState(
        current_time=get_run_world_time(run),
        current_tick=run.current_tick,
        tick_minutes=run.tick_minutes,
        locations=location_states,
        agents=agent_states,
        world_effects=get_run_world_effects(run),
        relationship_contexts=relationship_contexts,
        active_conversations=active_conversations,
        topology=build_authoritative_world_map(
            locations,
            town=(run.metadata_json or {}).get("town_society"),
            scenario_id=run.scenario_type,
            run_id=run_id,
        ),
        embodiment_catalog=load_embodiment_catalog_for_scenario(run.scenario_type),
        social_spatial_config=load_social_spatial_config_for_scenario(run.scenario_type),
        location_zone_ids={
            f"{run_id}-{zone.location_id}": zone.id
            for zone in (spatial_manifest.zones if spatial_manifest else [])
        },
        world_seed=run.world_seed or 0,
        assets=assets,
        market_listings=market_listings,
        economic_balances=economic_balances,
        town_business=business_snapshot(run),
        **resolve_sleep_config_for_scenario(run.scenario_type),
    )

    return LoadedTickData(
        run=run,
        world=world,
        agent_data=agent_data,
        agents=agents,
        director_plan=director_plan,
    )
