"""Heuristics for bundle-world fallback decisions."""

from __future__ import annotations

from app.cognition.claude.decision_utils import RuntimeDecision
from app.scenario.runtime_config import RuntimeRoleSemantics
from app.sim.types import RuntimeWorldContext

_HELLO = "嗨，刚好碰到你，聊两句吧。"
_QUESTION = "嗨，今天怎么样？"
_INVITE = "挺好的。要不要去广场散散步？"
_ACCEPT = "好啊，咱们在喷泉旁边碰头吧。"
_FOUNTAIN = "你也到了。走，我们去看看喷泉。"
_SPLASH = "水花飘过来了，咱们往后站一点。"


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

    if nearby_agent_id and (target_agent_id is None or target_agent_id == nearby_agent_id):
        conversation = world.get("conversation_state") or {}
        if (
            scenario_id == "narrative_world"
            and conversation
            and not (message_hint or scene_goal or target_agent_id or location_hint)
        ):
            last = conversation.get("last_message_summary")
            plaza = next(
                (
                    p
                    for p in world.get("social_location_ids", [])
                    if p == "plaza" or p.endswith("-plaza")
                ),
                None,
            )
            speaker = conversation.get("active_speaker_id")
            pair = len(conversation.get("participant_ids", ())) == 2
            if pair and plaza and current_location_id != plaza and last == _ACCEPT:
                return RuntimeDecision(action_type="move", target_location_id=plaza)
            if speaker and speaker != nearby_agent_id:
                return RuntimeDecision(action_type="rest")
            if plaza and current_location_id != plaza:
                if last == _INVITE:
                    message_hint = _ACCEPT
                elif (
                    pair
                    and last in (_HELLO, _QUESTION)
                    and world.get("current_location_type") == "home"
                ):
                    message_hint = _INVITE
            elif plaza and current_location_id == plaza:
                if last == _FOUNTAIN:
                    message_hint = _SPLASH
                elif last == _SPLASH:
                    return RuntimeDecision(action_type="rest")
                elif last in (_HELLO, _QUESTION):
                    message_hint = _FOUNTAIN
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

    if home_location_id and home_location_id != current_location_id:
        return RuntimeDecision(
            action_type="move",
            target_location_id=home_location_id,
        )

    return RuntimeDecision(action_type="rest")
