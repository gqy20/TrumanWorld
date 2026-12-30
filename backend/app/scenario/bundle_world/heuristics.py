"""Heuristics for bundle-world fallback decisions."""

from __future__ import annotations

from app.agent.goals import eligible_peers, joint_goal
from app.agent.social_policy import cooling_down, policy, trace
from app.agent.replanning import replan
from app.agent.social_visit import visit
from app.cognition.claude.decision_utils import RuntimeDecision
from app.scenario.runtime_config import RuntimeRoleSemantics
from app.sim.social import (
    ACCEPT,
    CONFIRM,
    DECLINE,
    GOODBYE,
    INVITE,
    TEACH,
    TOMORROW,
    invite_skill,
    outing,
    plaza_id,
    work_message,
)
from app.sim.types import RuntimeWorldContext
from app.sim.shared_topics import ANSWERS, FOLLOW_UP, QUESTIONS

_HELLO = "嗨，刚好碰到你，聊两句吧。"
_QUESTION = "嗨，今天怎么样？"
_FOUNTAIN = "你也到了。走，我们去看看喷泉。"
_SPLASH = "水花飘过来了，咱们往后站一点。"
_RENDEZVOUS = "刚才说好在喷泉边碰头，我一眼就看见你了。"
_COFFEE = "刚才在喷泉边吹了风，去喝杯咖啡暖暖手吧？"
_AFTER_COFFEE = "我得去上班了。回头见。"


def _in_shift(world: RuntimeWorldContext, *, commuting=False) -> bool:
    schedule = world.get("work_schedule") or {}
    if "start_hour" not in schedule:
        return True
    days = schedule.get("work_days")
    if days and world.get("weekday_name", "").lower() not in days:
        return False
    now = world["hour"] * 60 + world.get("minute", 0)
    # Allow a quarter hour for travel, or one step on coarser clocks.
    lead = max(15, world.get("tick_minutes", 5)) if commuting else 0
    return schedule["start_hour"] * 60 - lead <= now < schedule.get("end_hour", 24) * 60


def _continue_day(world: RuntimeWorldContext, nearby: str | None) -> RuntimeDecision | None:
    """Continue a shared outing or resume the resident's own goal."""
    where = world.get("current_location_id")
    place = world.get("current_location_type")
    goal = world.get("current_goal")
    workplace = world.get("workplace_location_id")
    blocked = world.get("unavailable_location_ids", [])
    conversation = world.get("conversation_state") or {}
    last = conversation.get("last_message_summary")
    memories = world.get("recent_memories", [])
    if (
        place == "plaza"
        and nearby
        and not conversation
        and any(
            m.get("related_agent_id") == nearby and ACCEPT in (m.get("content") or "")
            for m in memories
        )
    ):
        return RuntimeDecision(action_type="talk", target_agent_id=nearby, message=_RENDEZVOUS)
    if place == "plaza" and nearby and last == _SPLASH:
        if conversation.get("active_speaker_id") == nearby:
            return RuntimeDecision(action_type="talk", target_agent_id=nearby, message=_COFFEE)
        return RuntimeDecision(action_type="rest")
    if place == "plaza" and last == _COFFEE:
        for activity in world.get("available_activities", []):
            if activity["activity_type"] != "drink_coffee":
                continue
            for target in activity["target_location_ids"]:
                if target not in blocked:
                    return RuntimeDecision(
                        action_type="start_activity",
                        target_location_id=target,
                        payload={"activity_type": "drink_coffee"},
                    )
        if workplace and workplace not in blocked:
            return RuntimeDecision(action_type="move", target_location_id=workplace)
    if not workplace or goal not in ("work", "commute") or workplace in blocked:
        return None
    offer = world.get("cafe_offer")
    if where == workplace and offer and not conversation:
        # Keep an hour of living expenses before choosing a morning coffee break.
        if (
            place == "office"
            and world.get("hour") == 10
            and world.get("minute", 0) < 15
            and offer["stock"] > 0
            and offer["cash"] >= offer["price"] + 60
            and "drink_coffee" not in world.get("recent_activity_completions", [])
            and offer["location_id"] not in blocked
            and any(
                activity["activity_type"] == "drink_coffee"
                and offer["location_id"] in activity["target_location_ids"]
                for activity in world.get("available_activities", [])
            )
        ):
            return RuntimeDecision(
                action_type="start_activity",
                target_location_id=offer["location_id"],
                payload={"activity_type": "drink_coffee"},
            )
        if place == "cafe" or offer["cash"] < offer["price"] + 60:
            return RuntimeDecision(action_type="work")
    if where == workplace and not nearby:
        return RuntimeDecision(action_type="work")
    if place == "cafe" and where != workplace and memories:
        if (
            nearby
            and not conversation
            and any(m.get("related_agent_id") == nearby for m in memories)
        ):
            return RuntimeDecision(
                action_type="talk", target_agent_id=nearby, message=_AFTER_COFFEE
            )
        return RuntimeDecision(action_type="move", target_location_id=workplace)
    if (
        where != workplace
        and not conversation
        and not world.get("pending_reply")
        and (not nearby or (goal == "commute" and memories))
    ):
        if (
            not nearby
            and where == world.get("home_location_id")
            and not _in_shift(world, commuting=True)
        ):
            return RuntimeDecision(action_type="rest")
        return RuntimeDecision(action_type="move", target_location_id=workplace)
    return None


def _get_guidance_value(world: RuntimeWorldContext, key: str) -> str | None:
    raw = world.get(key) or world.get(f"director_{key}")
    return raw if isinstance(raw, str) and raw else None


def _build_fallback_message(
    *,
    world_role: str | None,
    scene_goal: str | None,
    message_hint: str | None,
    semantics: RuntimeRoleSemantics | None = None,
) -> str:
    resolved = semantics or RuntimeRoleSemantics()
    if message_hint:
        return message_hint
    if scene_goal == "gather":
        return "我们去广场那边看看吧。"
    if world_role in set(resolved.support_roles):
        return _HELLO
    return _QUESTION


def build_bundle_world_decision(
    *,
    world: RuntimeWorldContext,
    scenario_id: str | None = None,
    nearby_agent_id: str | None,
    current_location_id: str | None,
    home_location_id: str | None,
    agent_id: str | None = None,
    semantics: RuntimeRoleSemantics | None = None,
) -> RuntimeDecision | None:
    world_role = world.get("world_role") if isinstance(world.get("world_role"), str) else None
    scene_goal = _get_guidance_value(world, "scene_goal")
    message_hint = _get_guidance_value(world, "message_hint")
    target_agent_id = _get_guidance_value(world, "target_agent_id")
    location_hint = _get_guidance_value(world, "location_hint")

    blocked = world.get("unavailable_location_ids", [])
    can_go_home = (
        home_location_id
        and home_location_id != current_location_id
        and home_location_id not in blocked
    )
    if current_location_id and current_location_id in blocked:
        if can_go_home:
            return RuntimeDecision(action_type="move", target_location_id=home_location_id)
        return RuntimeDecision(action_type="rest", payload={"intent_source": "social_pause"})
    notice = scene_goal in ("shutdown", "power_outage")
    if notice:
        # A closure is a constraint, not a destination or a line to repeat.
        scene_goal = message_hint = target_agent_id = location_hint = None
    elif location_hint in blocked:
        return RuntimeDecision(action_type="rest", payload={"intent_source": "social_pause"})

    if scene_goal == "activity" and location_hint:
        if location_hint != current_location_id:
            return RuntimeDecision(action_type="move", target_location_id=location_hint)
        if not nearby_agent_id:
            return RuntimeDecision(action_type="rest", payload={"intent_source": "social_pause"})

    autonomous = scenario_id == "narrative_world" and not (
        message_hint
        or scene_goal
        or target_agent_id
        or location_hint
        or (world.get("director_directives") and not notice)
    )
    conversation = world.get("conversation_state") or {}
    relationship = world.get("nearby_relationship") or {}
    trust = relationship.get("trust", 0.0)
    plaza = plaza_id(world.get("social_location_ids", []))
    available = plaza and plaza not in world.get("unavailable_location_ids", [])
    invitation = TOMORROW if world.get("hour", 0) >= 18 else INVITE
    on_duty = (
        bool(current_location_id)
        and current_location_id == world.get("workplace_location_id")
        and world.get("current_goal") in ("work", "commute")
        and _in_shift(world)
    )
    plan = outing(world.get("growth", []))
    today = world.get("current_time", "")[:10]
    pending = plan and plan["state"] == "open" and today <= plan["due"]
    if autonomous:
        trace("autonomous")
        trace("nearby" if nearby_agent_id else "alone")
    if autonomous and (choice := replan(world, nearby_agent_id)):
        return choice
    if autonomous and can_go_home and not conversation:
        # A cafe may stay open beyond the town's usual social hours.
        goal = world.get("current_goal")
        open_cafe = (world.get("cafe_offer") or {}).get("location_id")
        if goal == "go_home" or (
            goal == "rest" and world.get("hour", 0) >= 22 and current_location_id != open_cafe
        ):
            return RuntimeDecision(action_type="move", target_location_id=home_location_id)
    if autonomous and nearby_agent_id:
        if conversation.get("last_message_summary") in (DECLINE, GOODBYE):
            return RuntimeDecision(action_type="rest", payload={"intent_source": "social_pause"})
        peers = eligible_peers(world, nearby_agent_id)
        if not peers:
            if on_duty and not conversation:
                return RuntimeDecision(action_type="work")
            return RuntimeDecision(action_type="rest", payload={"intent_source": "social_pause"})
        if (
            not pending
            and not on_duty
            and not message_hint
            and policy.get().follow_up
            and conversation.get("turn_count") == 2
            and len(conversation.get("participant_ids", [])) == 2
            and conversation.get("active_speaker_id") == nearby_agent_id
            and (reply := FOLLOW_UP.get(conversation.get("last_message_summary")))
        ):
            return RuntimeDecision(
                action_type="talk",
                target_agent_id=nearby_agent_id,
                message=reply,
                payload={"intent_source": "direct_reply"},
            )
        if (
            len(conversation.get("participant_ids", [])) == 2
            and conversation.get("active_speaker_id") == nearby_agent_id
            and (answer := ANSWERS.get(conversation.get("last_message_summary")))
        ):
            return RuntimeDecision(
                action_type="talk",
                target_agent_id=nearby_agent_id,
                message=answer,
                payload={"intent_source": "direct_reply"},
            )
        if not conversation and not pending and not world.get("pending_reply"):
            for peer in peers:
                topic = (world.get("shared_topics", {}).get(peer) or {}).get("topic")
                if topic in QUESTIONS:
                    return RuntimeDecision(
                        action_type="talk",
                        target_agent_id=peer,
                        message=QUESTIONS[topic],
                        payload={"intent_source": "shared_topic"},
                    )
        skill = invite_skill(world.get("growth", []))
        if (
            not conversation
            and nearby_agent_id in peers
            and skill
            and not pending
            and trust >= 0.4
            and available
            and plaza != current_location_id
        ):
            if (
                skill["state"] == "enabled"
                and relationship.get("relationship_level") == "acquaintance"
            ):
                return RuntimeDecision(
                    action_type="talk", target_agent_id=nearby_agent_id, message=TEACH
                )
        if (
            not policy.get().rank_reports
            and nearby_agent_id in peers
            and (
                not conversation
                or (
                    conversation.get("active_speaker_id") == nearby_agent_id
                    and conversation.get("last_message_summary") in (_HELLO, _QUESTION)
                )
            )
            and (message := work_message(world, nearby_agent_id))
        ):
            return RuntimeDecision(
                action_type="talk", target_agent_id=nearby_agent_id, message=message
            )
    if autonomous:
        choice = _continue_day(world, nearby_agent_id)
        if choice:
            return choice

        if not pending and policy.get().visits and (choice := visit(world, nearby_agent_id)):
            trace("visit_" + choice.action_type)
            return choice

    if autonomous and nearby_agent_id and not pending:
        greeted = (
            conversation.get("active_speaker_id") == nearby_agent_id
            and len(conversation.get("participant_ids", ())) == 2
            and conversation.get("last_message_summary") in (_HELLO, _QUESTION)
        )
        if not conversation or (greeted and current_location_id != plaza):
            direct = skill and skill["state"] in ("trial", "enabled")
            selected = joint_goal(
                world,
                peers,
                nearby_agent_id,
                invite_ready=bool(
                    (direct or greeted)
                    and available
                    and plaza != current_location_id
                    and (invitation == TOMORROW or not on_duty)
                ),
            )
            if selected.name == "move":
                return RuntimeDecision(action_type="move", target_location_id=selected.target)
            if selected.name in ("work", "rest"):
                return RuntimeDecision(action_type=selected.name)
            if selected.name == "report":
                message_hint = work_message(world, selected.target)
            elif selected.name == "invite":
                message_hint = invitation
            elif selected.name == "check_in":
                message_hint = "最近有什么新鲜事，想跟我聊聊吗？"
            nearby_agent_id = selected.target

    if nearby_agent_id and (target_agent_id is None or target_agent_id == nearby_agent_id):
        if autonomous and conversation:
            last = conversation.get("last_message_summary")
            speaker = conversation.get("active_speaker_id")
            pair = len(conversation.get("participant_ids", ())) == 2
            if pair and available and current_location_id != plaza and last == ACCEPT:
                return RuntimeDecision(action_type="move", target_location_id=plaza)
            if speaker and speaker != nearby_agent_id:
                return RuntimeDecision(action_type="rest")
            if plaza and current_location_id != plaza:
                if last == INVITE and on_duty:
                    message_hint = GOODBYE
                elif last in (INVITE, TOMORROW):
                    message_hint = (
                        (CONFIRM if last == TOMORROW else ACCEPT)
                        if available and pair and trust >= 0.4 and not pending
                        else DECLINE
                    )
            elif plaza and current_location_id == plaza:
                if last == _FOUNTAIN:
                    message_hint = _SPLASH
                elif last == _SPLASH:
                    return RuntimeDecision(action_type="rest")
                elif last in (_HELLO, _QUESTION, _RENDEZVOUS):
                    message_hint = _FOUNTAIN
        elif (
            autonomous
            and not message_hint
            and not world.get("pending_reply")
            and home_location_id
            and current_location_id == home_location_id
            and cooling_down(world)
        ):
            # Switching neighbors at home should not restart the same small talk.
            return RuntimeDecision(action_type="rest", payload={"intent_source": "social_pause"})
        return RuntimeDecision(
            action_type="talk",
            target_agent_id=nearby_agent_id,
            message=_build_fallback_message(
                world_role=world_role,
                scene_goal=scene_goal,
                message_hint=message_hint,
                semantics=semantics,
            ),
        )

    if location_hint and location_hint != current_location_id:
        return RuntimeDecision(
            action_type="move",
            target_location_id=location_hint,
        )

    if can_go_home:
        return RuntimeDecision(
            action_type="move",
            target_location_id=home_location_id,
        )

    return RuntimeDecision(action_type="rest")
