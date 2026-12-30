"""Rank voluntary goals using only this resident's visible evidence."""

from contextvars import ContextVar
from dataclasses import dataclass

from app.agent.outing_cost import repetition
from app.agent.social_motives import maintenance
from app.agent.social_policy import cooling_down, policy, trace
from app.sim.social import work_message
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
        bonus = (
            maintenance(world, peer, world.get("nearby_relationship") or {})
            if policy.get().motives
            else 0
        )
        if bonus:
            trace("maintenance")
        config = policy.get()
        cost = config.repeat_weight if recent else 0
        if config.decay:
            cost = round(
                repetition(world, peer, hours=repeat_hours.get(), follow_up=follow_up)
                * config.repeat_weight
                / 48
            )
        recent = cost > 0
        if recent:
            trace("repeat_discount")
        recently_talked = any(
            m.get("related_agent_id") == peer and m.get("event_type") in ("talk", "speech")
            for m in world.get("recent_memories", [])
        )
        choices.append(
            Goal(
                "check_in" if recent or follow_up else "greet",
                peer,
                {
                    "base": 48,
                    "trust": trust,
                    "belonging": social,
                    "maintenance": bonus,
                    "unfinished": 24 if follow_up else 0,
                    "repeat": -round(3 * cost / 8)
                    if recent
                    else (-6 if recently_talked and not follow_up else 0),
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
                        "maintenance": bonus,
                        "repeat": -cost,
                    },
                )
            )
        if work_message(world, peer):
            choices.append(Goal("report", peer, {"report": policy.get().report_weight}))
    return sorted(choices, key=lambda item: -item.score)


def eligible_peers(world: RuntimeWorldContext, primary: str) -> list[str]:
    peers = [primary]
    if (
        policy.get().multi_peer
        and world.get("self_id")
        and not world.get("conversation_state")
        and not world.get("pending_reply")
    ):
        peers.extend(
            sorted(
                {p["id"] for p in world.get("location_occupants", [])} - {primary, world["self_id"]}
            )
        )
    if not world.get("conversation_state") and not world.get("pending_reply"):
        active = [peer for peer in peers if not cooling_down(world, peer)]
        trace("cooldown", len(peers) - len(active))
        peers = active
    trace("candidate_peers", len(peers))
    return peers


def invitation_blocker(relation):
    if relation.get("trust", 0) < 0.4:
        return "low_trust"
    if relation.get("relationship_level") not in ("family", "close_friend", "friend"):
        return "unfamiliar"
    return None


def joint_goal(
    world: RuntimeWorldContext, peers: list[str], primary: str, *, invite_ready: bool
) -> Goal:
    candidates = []
    for peer in peers:
        relation = (
            (world.get("nearby_relationship") or {})
            if peer == primary
            else world.get("peer_relationships", {}).get(peer, {})
        )
        blocker = invitation_blocker(relation)
        can_invite = invite_ready and not blocker
        if invite_ready:
            trace(blocker or "invite_eligible")
        context = {**world, "nearby_relationship": relation}
        ranked = rank_goals(context, peer, can_invite=can_invite)
        candidates.append(ranked[0])
    selected = max(candidates, key=lambda goal: goal.score)
    trace("choice_" + selected.name)
    return selected
