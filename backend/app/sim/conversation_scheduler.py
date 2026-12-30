from __future__ import annotations

from dataclasses import dataclass, field
from uuid import uuid4

from app.sim.action_resolver import ActionIntent
from app.sim.town_civic import cafe_closed
from app.sim.world import WorldState

MAX_CONVERSATION_TURNS = 6


@dataclass
class ConversationSession:
    id: str
    location_id: str
    participant_ids: list[str]
    active_speaker_id: str
    turn_order: list[str] = field(default_factory=list)
    is_new: bool = True
    started_tick_no: int = 0
    turn_count: int = 0


@dataclass(frozen=True)
class ConversationAssignment:
    agent_id: str
    conversation_id: str | None
    role: str
    reason: str


class ConversationScheduler:
    """Build minimal conversation sessions from talk intents.

    This first version preserves the current one-to-one talk semantics while
    moving reservation logic into an explicit scheduler that can later grow
    into small-group / group conversation assignment.
    """

    def schedule(
        self,
        intents: list[ActionIntent],
        world: WorldState,
    ) -> tuple[list[ConversationSession], dict[str, ConversationAssignment]]:
        sessions: list[ConversationSession] = []
        assignments: dict[str, ConversationAssignment] = {}
        occupied_agents: set[str] = set()
        paired: set[str] = set()
        session_by_id: dict[str, ConversationSession] = {}
        session_by_participant: dict[str, str] = {}

        talk_intents = self._ordered_talk_intents(intents)
        if not talk_intents:
            return sessions, assignments
        continuing = {
            member
            for c in world.active_conversations.values()
            if c.phase == "open" and c.last_tick_no >= max(0, world.current_tick - 1)
            for member in c.participant_ids
        }
        # A late shift needs active service on every tick, including the first greeting.
        shop = world.town_business

        def serving(agent_id):
            if (
                not shop
                or shop.get("closing_shift", {}).get("day") != world.current_time.date().isoformat()
                or world.current_time.hour < shop["closing_hour"] - 4
            ):
                return False
            worker = world.get_agent(agent_id)
            return (
                worker is not None
                and worker.location_id == worker.workplace_id == shop["location_id"]
                and not cafe_closed(world, worker.location_id)
                and not world.has_restriction(agent_id, "work_ban", scope_value="work")
            )

        busy = {
            i.agent_id
            for i in intents
            if i.action_type in ("move", "start_activity", "interrupt_activity")
            or (i.action_type == "work" and (i.agent_id in continuing or serving(i.agent_id)))
        }
        for agent_id in busy:
            assignments[agent_id] = ConversationAssignment(
                agent_id=agent_id, conversation_id=None, role="acting", reason="committed_action"
            )

        for conversation in world.active_conversations.values():
            if busy.intersection(conversation.participant_ids):
                continue
            if conversation.last_tick_no < max(0, world.current_tick - 1):
                continue
            if conversation.phase != "open" or conversation.turn_count >= MAX_CONVERSATION_TURNS:
                continue
            session = ConversationSession(
                id=conversation.id,
                location_id=conversation.location_id,
                participant_ids=list(conversation.participant_ids),
                active_speaker_id=conversation.active_speaker_id,
                turn_order=list(conversation.participant_ids),
                is_new=False,
                started_tick_no=conversation.started_tick_no,
                turn_count=conversation.turn_count,
            )
            session_by_id[session.id] = session
            for participant_id in session.participant_ids:
                session_by_participant[participant_id] = session.id

        for intent in talk_intents:
            actor = world.get_agent(intent.agent_id)
            target_id = intent.target_agent_id
            target = world.get_agent(target_id) if target_id else None
            if actor is None or target is None or target.id in busy or actor.id in busy:
                continue
            is_encounter = isinstance(intent.payload.get("encounter_id"), str)
            if (actor.movement is not None or target.movement is not None) and not is_encounter:
                continue
            if actor.room_id != target.room_id or (
                actor.location_id != target.location_id and not is_encounter
            ):
                continue
            target_session_id = session_by_participant.get(target.id)
            actor_session_id = session_by_participant.get(actor.id)
            if target.id in paired and actor_session_id != target_session_id:
                continue
            if actor.id in occupied_agents:
                existing_assignment = assignments.get(actor.id)
                if (
                    existing_assignment is not None
                    and existing_assignment.role == "listener"
                    and existing_assignment.conversation_id is not None
                    and existing_assignment.conversation_id == target_session_id
                ):
                    assignments[actor.id] = ConversationAssignment(
                        agent_id=actor.id,
                        conversation_id=existing_assignment.conversation_id,
                        role="listener",
                        reason="reciprocal_talk_listener",
                    )
                    continue
                if actor.id not in assignments:
                    assignments[actor.id] = ConversationAssignment(
                        agent_id=actor.id,
                        conversation_id=None,
                        role="none",
                        reason="participant_busy",
                    )
                continue

            if intent.payload.get("intent_source") in ("outing", "direct_reply", "shared_topic"):
                if target_session_id and (
                    target_session_id != actor_session_id
                    or len(session_by_id[target_session_id].participant_ids) != 2
                ):
                    assignments[actor.id] = ConversationAssignment(
                        actor.id, None, "blocked", "target_busy"
                    )
                    continue
                # The addressed pair must finish this turn before another person can join.
                paired.update((actor.id, target.id))

            if (
                actor_session_id is not None
                and actor_session_id == target_session_id
                and actor_session_id in session_by_id
            ):
                session = session_by_id[actor_session_id]
                self._append_session_once(sessions, session)
                session.location_id = actor.location_id
                session.active_speaker_id = actor.id
                occupied_agents.add(actor.id)
                assignments[actor.id] = ConversationAssignment(
                    agent_id=actor.id,
                    conversation_id=session.id,
                    role="speaker",
                    reason="conversation_continues",
                )
                for participant_id in session.participant_ids:
                    if participant_id == actor.id:
                        continue
                    occupied_agents.add(participant_id)
                    assignments[participant_id] = ConversationAssignment(
                        agent_id=participant_id,
                        conversation_id=session.id,
                        role="listener",
                        reason="conversation_continuation_listener",
                    )
                continue

            if target_session_id is not None:
                session = session_by_id[target_session_id]
                self._append_session_once(sessions, session)
                session.location_id = actor.location_id
                # If actor is already the active speaker in this session (e.g., Lin
                # continues talking to Mei across ticks), keep them as speaker so their
                # talk intent is not wrongly rejected.
                if session.active_speaker_id == actor.id:
                    assignments[actor.id] = ConversationAssignment(
                        agent_id=actor.id,
                        conversation_id=session.id,
                        role="speaker",
                        reason="active_speaker_continues",
                    )
                else:
                    if actor.id not in session.participant_ids:
                        session.participant_ids.append(actor.id)
                        session.turn_order.append(actor.id)
                        occupied_agents.add(actor.id)
                        session_by_participant[actor.id] = session.id
                    assignments[actor.id] = ConversationAssignment(
                        agent_id=actor.id,
                        conversation_id=session.id,
                        role="listener",
                        reason="conversation_joiner",
                    )
                continue

            if target.id in occupied_agents:
                if actor.id not in assignments:
                    assignments[actor.id] = ConversationAssignment(
                        agent_id=actor.id,
                        conversation_id=None,
                        role="none",
                        reason="participant_busy",
                    )
                continue

            session = ConversationSession(
                id=str(uuid4()),
                location_id=actor.location_id,
                participant_ids=[actor.id, target.id],
                active_speaker_id=actor.id,
                turn_order=[actor.id, target.id],
                started_tick_no=world.current_tick,
            )
            sessions.append(session)
            session_by_id[session.id] = session
            occupied_agents.add(actor.id)
            occupied_agents.add(target.id)
            session_by_participant[actor.id] = session.id
            session_by_participant[target.id] = session.id
            assignments[actor.id] = ConversationAssignment(
                agent_id=actor.id,
                conversation_id=session.id,
                role="speaker",
                reason="talk_initiator",
            )
            assignments[target.id] = ConversationAssignment(
                agent_id=target.id,
                conversation_id=session.id,
                role="listener",
                reason="talk_target",
            )

        return sessions, assignments

    @staticmethod
    def _append_session_once(
        sessions: list[ConversationSession], session: ConversationSession
    ) -> None:
        if all(current.id != session.id for current in sessions):
            sessions.append(session)

    @staticmethod
    def _ordered_talk_intents(intents: list[ActionIntent]) -> list[ActionIntent]:
        talk_intents = [intent for intent in intents if intent.action_type == "talk"]
        priority = {"outing": 0, "direct_reply": 1, "pending_reply_bias": 2, "shared_topic": 3}
        return sorted(
            talk_intents, key=lambda i: priority.get(str(i.payload.get("intent_source")), 4)
        )
