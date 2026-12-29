from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.sim.world import LocationState


def room_at(location, home, unit, movement) -> str | None:
    """Units are local to a building. Visitors share the lobby, never a resident's room."""
    if unit and location and location == home and not movement:
        return f"{location}/{unit}"
    return None


def current_room(person) -> str | None:
    return room_at(
        person.current_location_id,
        person.home_location_id,
        (person.profile or {}).get("home_room"),
        person.movement,
    )


def resolve_agent_location_id(
    *,
    current_location_id: str | None,
    home_location_id: str | None,
    location_states: dict[str, LocationState],
) -> str:
    location_id = current_location_id or home_location_id
    if location_id is not None:
        return location_id
    return next(iter(location_states.keys()), "unknown")
