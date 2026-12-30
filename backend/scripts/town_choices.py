"""Build a short menu from reachable venues and the people a resident can see."""

from dataclasses import dataclass, field

from app.agent.goals import eligible_peers, invitation_blocker
from app.cognition.types import AgentDecisionResult
from app.sim.shared_topics import ANSWERS, QUESTIONS
from app.sim.social import (
    ACCEPT,
    CONFIRM,
    INVITE,
    TOMORROW,
    VERIFY,
    WORK_ACCOUNT,
    WORK_RELAY,
    invite_skill,
    outing,
    plaza_id,
    work_message,
)

REPORTS = {
    WORK_ACCOUNT: "分享自己在这里工作的经验",
    WORK_RELAY: "转述听来的工作线索",
    VERIFY: "说明线索仍需向当事人核实",
}
SOCIAL_CHOICES = ("resume", "invite", "report")

VENUES = {"cafe": "咖啡馆", "plaza": "广场", "shop": "商店"}
ACTIVITIES = {
    "drink_coffee": "点咖啡坐下喝",
    "prepare_meal": "自己做饭",
    "relax_at_home": "在沙发上歇会儿",
    "sit_in_plaza": "在广场找座位休息",
}


@dataclass(frozen=True)
class Change:
    role: str
    action: str
    kind: str
    target: str | None = None
    peer: str | None = None
    activity: str | None = None
    type_changed: bool = True
    message: str | None = field(default=None, repr=False)

    def matches(self, event):
        public = {"talk": "speech", "start_activity": "activity_started"}.get(
            self.action, self.action
        )
        if public != event["event_type"]:
            return False
        if self.action == "talk":
            return self.peer == event.get("target_agent_id")
        if self.action == "move":
            return self.target == event["payload"].get("to_location_id")
        if self.action == "start_activity":
            return self.activity == event["payload"].get(
                "activity_type"
            ) and self.target == event.get("location_id")
        return True


def direct_question(world, base, previous, run_id):
    """Only an addressed, live question. Never forward unverified transcript or player text."""
    chat = world.get("conversation_state") or {}
    peer, me = base.target_agent_id, world.get("self_id")
    last = chat.get("last_message_summary") or ""
    if (
        base.action_type != "talk"
        or not me
        or not peer
        or peer == me
        or peer != chat.get("active_speaker_id")
        or peer != world.get("nearby_agent_id")
        or set(chat.get("participant_ids", [])) != {me, peer}
        or chat.get("phase") == "closing"
        or chat.get("turn_count", 0) >= 4
        or (world.get("pending_reply") or {}).get("from_agent_id", peer) != peer
    ):
        return None
    if base.payload.get("intent_source") == "direct_reply" and last in ANSWERS:
        return last
    if (
        run_id
        and "？" in last
        and any(
            change.message == last and change.peer == me and f"{run_id}-{change.role}" == peer
            for change in previous
        )
    ):
        return last
    return None


def protected(world, base, *, replying=False):
    plan = outing(world.get("growth", []))
    return (
        base.directive_id
        or world.get("director_directives")
        or world.get("scene_goal")
        or base.payload.get("intent_source") == "social_pause"
        or base.action_type == "start_activity"
        or (
            base.action_type == "work"
            and world.get("workplace_location_id")
            and world["workplace_location_id"]
            == world.get("current_location_id")
            == (world.get("cafe_offer") or {}).get("location_id")
        )
        or (world.get("conversation_state") and base.action_type != "talk")
        or (world.get("pending_reply") and not replying)
        or str(world.get("current_goal")).startswith("move:")
        or (world.get("hour", 0) >= 21 and base.action_type == "move")
        or (
            world.get("current_goal") in ("commute", "work", "go_home")
            and base.action_type == "move"
        )
        or world.get("current_location_id") in world.get("unavailable_location_ids", [])
        or (
            plan
            and plan["state"] == "open"
            and plan["due"] == world.get("current_time", "")[:10]
            and world.get("hour", 0) < 12
        )
    )


def visit_arrival(world, allowed, trip, elapsed):
    if (
        not trip
        or world.get("conversation_state")
        or world.get("current_goal") not in ("wander", "talk", "rest")
    ):
        return None
    started, venue, peer = trip
    if not peer or venue != world.get("current_location_id") or not 0 < elapsed - started <= 20:
        return None
    # Look for a familiar face only after arriving. No remote tracking or guaranteed meeting.
    present = {p["id"] for p in world.get("location_occupants", [])}
    topic = world.get("shared_topics", {}).get(peer, {}).get("topic")
    if (
        peer in present
        and topic in QUESTIONS
        and "talk" in allowed
        and peer in eligible_peers(world, peer)
    ):
        return AgentDecisionResult(
            "talk",
            target_agent_id=peer,
            message=QUESTIONS[topic],
            payload={"intent_source": "shared_topic"},
        )
    if peer not in present and not (present - {world.get("self_id")}) and "rest" in allowed:
        return AgentDecisionResult("rest")
    return None


def options(world, allowed, base, *, can_walk, can_act, replying=False):
    if replying:
        return (
            {"keep": "沿用原回应", "talk0": "直接回答对方的问题"},
            {
                "keep": base,
                "talk0": AgentDecisionResult(
                    "talk",
                    target_agent_id=base.target_agent_id,
                    payload={"intent_source": "direct_reply"},
                ),
            },
            {},
        )
    here = world.get("current_location_id")
    goal = world.get("current_goal")
    active = world.get("conversation_state")
    offer = world.get("cafe_offer") or {}
    existing = {
        TOMORROW: "约对方明早去广场散步",
        INVITE: "邀对方去广场散步",
        CONFIRM: "确认明早去广场",
        ACCEPT: "接受散步邀请",
    }
    keep = existing.get(base.message, f"沿用原定动作 {base.action_type}")
    if base.message in QUESTIONS.values():
        keep = "接着问昨天的话题"
    choices = {"keep": keep}
    results = {"keep": base}
    visits = {}
    if "rest" in allowed and base.action_type != "rest":
        choices["rest"] = "短暂休息"
        results["rest"] = AgentDecisionResult("rest")
    peer = world.get("nearby_agent_id")
    people = {p["id"]: p.get("name", "邻居") for p in world.get("location_occupants", [])}
    topics = world.get("shared_topics", {})
    free = (
        goal in ("talk", "wander", "rest")
        and 6 <= world.get("hour", 0) < 21
        and not active
        and not world.get("pending_reply")
        and not world.get("encounter_opportunity")
        and not any(
            r.get("kind") in ("outing", "commitment") and r.get("state") == "open"
            for r in world.get("growth", [])
        )
    )
    if peer and "talk" in allowed:
        plaza = plaza_id(world.get("social_location_ids", []))
        skill = invite_skill(world.get("growth", []))
        can_invite = (
            free
            and world["hour"] >= 18
            and skill
            and skill["state"] in ("trial", "enabled")
            and plaza
            and plaza != here
            and plaza not in world.get("unavailable_location_ids", [])
        )
        peers = eligible_peers(world, peer)
        peers.sort(key=lambda other: (other not in topics, other != peer))
        for i, other in enumerate(peers[:3]):
            if other == world.get("self_id") or (people and other not in people):
                continue
            topic = (topics.get(other) or {}).get("topic")
            label = people.get(other, "身边的人")
            code = f"talk{i}"
            choices[code] = f"和{label}聊聊"
            if topic in QUESTIONS and not active:
                choices[code] += f"，可接着聊昨天的{topic}"
            results[code] = AgentDecisionResult("talk", target_agent_id=other)
            if not free or other not in people:
                continue
            if topic in QUESTIONS:
                choices[f"resume{i}"] = f"追问{label}昨天谈到的{topic}"
                results[f"resume{i}"] = AgentDecisionResult(
                    "talk",
                    target_agent_id=other,
                    message=QUESTIONS[topic],
                    payload={"intent_source": "shared_topic"},
                )
            relation = (
                (world.get("nearby_relationship") or {})
                if other == peer
                else world.get("peer_relationships", {}).get(other, {})
            )
            if can_invite and not invitation_blocker(relation):
                choices[f"invite{i}"] = f"约{label}明早去广场散步，等对方确认"
                results[f"invite{i}"] = AgentDecisionResult(
                    "talk", target_agent_id=other, message=TOMORROW
                )
            tip = work_message(world, other)
            if tip in REPORTS:
                choices[f"report{i}"] = f"向{label}{REPORTS[tip]}"
                results[f"report{i}"] = AgentDecisionResult(
                    "talk", target_agent_id=other, message=tip
                )
    if free and can_walk and "move" in allowed:
        blocked = world.get("unavailable_location_ids", [])
        for i, (target, kind) in enumerate(world.get("public_destinations", {}).items()):
            if kind not in VENUES or target == here or target in blocked:
                continue
            if target != base.target_location_id:
                code = f"walk{i}"
                choices[code] = f"自己去{VENUES[kind]}散步"
                results[code] = AgentDecisionResult(
                    "move", target_location_id=target, payload={"intent_source": "self_walk"}
                )
            if len(visits) >= 3:
                continue
            for other, row in topics.items():
                if (
                    row.get("venue") == target
                    and other not in people
                    and row.get("topic") in QUESTIONS
                ):
                    visit = f"visit{len(visits)}"
                    choices[visit] = (
                        f"回{VENUES[kind]}找昨天聊{row['topic']}的{row.get('name') or '熟人'}，不确定对方在不在"
                    )
                    visits[visit] = other
                    results[visit] = AgentDecisionResult(
                        "move", target_location_id=target, payload={"intent_source": "social_visit"}
                    )
                    if len(visits) == 3:
                        break
    if free and can_act and "start_activity" in allowed:
        for row in world.get("available_activities", []):
            kind = row["activity_type"]
            if kind not in ACTIVITIES or here not in row["target_location_ids"]:
                continue
            if kind in ("prepare_meal", "relax_at_home") and here != world.get("home_location_id"):
                continue
            if kind == "drink_coffee" and (
                offer.get("location_id") != here
                or offer.get("stock", 0) <= 0
                or offer.get("cash", 0) < offer.get("price", 0) + 60
            ):
                continue
            choices[kind] = ACTIVITIES[kind]
            results[kind] = AgentDecisionResult(
                "start_activity", target_location_id=here, payload={"activity_type": kind}
            )
    return choices, results, visits
