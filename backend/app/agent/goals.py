"""Rank voluntary goals using only this resident's visible evidence."""

from contextvars import ContextVar
from dataclasses import dataclass

from app.sim.types import RuntimeWorldContext

DEFAULT_REPEAT_HOURS = 24
repeat_hours = ContextVar("repeat_hours", default=DEFAULT_REPEAT_HOURS)


@dataclass(frozen=True)
class Goal:
    name: str
    target: str | None
    factors: dict[str, int]

    @property
    def score(self) -> int:
        return sum(self.factors.values())


def rank_goals(world: RuntimeWorldContext, peer: str, *, can_invite: bool) -> list[Goal]:
    """Apply after commitments and mandatory responses. Scores never enter public actions."""
    mental = world.get("self_mental_state") or {}
    pressure = mental.get("dominant_need") if mental.get("need_pressure") else None
    goal = world.get("current_goal")
    rules = world.get("world_rules_summary") or {}
    allowed = rules.get("available_actions", ("work", "move", "talk", "rest"))
    choices = [
        Goal(
            "rest",
            None,
            {
                "base": 20,
                "recovery": 60 if pressure == "physiological" else 0,
                "schedule": 16 if goal == "rest" else 0,
            },
        )
    ]
    workplace = world.get("workplace_location_id")
    if (
        workplace
        and workplace not in world.get("unavailable_location_ids", [])
        and goal in ("work", "commute")
    ):
        action = "work" if world.get("current_location_id") == workplace else "move"
        if action in allowed:
            choices.append(
                Goal(
                    action,
                    workplace,
                    {"schedule": 45, "need": 24 if pressure in ("esteem", "safety") else 0},
                )
            )
    if "talk" in allowed:
        last = world.get("last_outing") or {}
        elapsed = (world.get("current_tick", 0) - last.get("tick_no", 0)) * world.get(
            "tick_minutes", 5
        )
        recent = last.get("related_agent_id") == peer and 0 <= elapsed < repeat_hours.get() * 60
        trust = round(10 * (world.get("nearby_relationship") or {}).get("trust", 0))
        social = 12 if pressure == "belonging" else 0
        follow_up = any(
            r.get("kind") in ("issue", "commitment")
            and r.get("state") == "open"
            and r.get("related_agent_id") == peer
            for r in world.get("growth", [])
        )
        choices.append(
            Goal(
                "check_in" if recent or follow_up else "greet",
                peer,
                {
                    "base": 48,
                    "trust": trust,
                    "belonging": social,
                    "unfinished": 24 if follow_up else 0,
                    "repeat": -18 if recent else 0,
                },
            )
        )
        if can_invite:
            choices.append(
                Goal(
                    "invite",
                    peer,
                    {
                        "base": 63,
                        "trust": trust,
                        "belonging": social,
                        "repeat": -48 if recent else 0,
                    },
                )
            )
        if (
            recent
            and world.get("self_id")
            and not world.get("conversation_state")
            and not world.get("pending_reply")
        ):
            seen = {world["self_id"], peer}
            seen.update(
                m.get("related_agent_id")
                for m in world.get("recent_memories", [])
                if m.get("event_type") in ("talk", "speech")
            )
            for other in sorted(
                p["id"] for p in world.get("location_occupants", []) if p["id"] not in seen
            ):
                choices.append(Goal("greet", other, {"new_contact": 44, "belonging": social}))
    return sorted(choices, key=lambda item: -item.score)
