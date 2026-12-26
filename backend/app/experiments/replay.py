"""In-memory paired runs. Private inputs stay outside the comparison report."""

import json
from dataclasses import asdict, dataclass, field
from hashlib import sha256
from time import perf_counter

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.director.service import DirectorEventService
from app.experiments.checkpoint import fork, translate
from app.experiments.metrics import disclosure_audit, metrics
from app.infra.settings import get_settings
from app.sim.action_resolver import ActionIntent, PlanUpdate
from app.sim.runner import intent_recording
from app.sim.service import SimulationService
from app.store.models import Agent, AgentGrowth, Event, Memory, Relationship, SimulationRun


@dataclass
class Trial:
    checkpoint: str
    version: str
    frames: list = field(default_factory=list, repr=False)
    timeline: list = field(default_factory=list)
    scores: dict = field(default_factory=dict)
    seconds: float = 0
    run_id: str = ""


def _restore(raw, ids):
    data = translate(raw, ids)
    if data["plan_update"]:
        data["plan_update"] = PlanUpdate(**data["plan_update"])
    return ActionIntent(**data)


def _hash(rows):
    return sha256(json.dumps(sorted(rows, key=str), sort_keys=True).encode()).hexdigest()


async def run_trial(
    engine, checkpoint, *, version, steps, commands=None, replay=None, subject=None, until_tick=None
):
    """commands maps zero-based step to one director request in parent coordinates."""
    settings = get_settings()
    if (
        settings.agent_backend != "heuristic"
        or settings.director_auto_intervention_enabled
        or settings.dynamic_rule_llm_review_enabled
    ):
        raise ValueError(
            "Use offline heuristic settings with automatic direction and LLM review off"
        )
    if steps < 1 or (
        replay and (steps != len(replay.frames) or checkpoint.digest != replay.checkpoint)
    ):
        raise ValueError("Replay requires matching checkpoint and frame count")
    if until_tick is not None and (until_tick < 1 or commands or replay):
        raise ValueError("Fixed time comparisons start from prepared worlds without replay")
    if commands and any(i < 0 or i >= steps for i in commands):
        raise ValueError("Command outside trial")
    branch = await fork(engine, checkpoint, label=version)
    key = branch.run_id
    inverse = {v: k for k, v in branch.ids.items()}
    trial = Trial(checkpoint.digest, version, run_id=key)
    start = perf_counter()
    async with AsyncSession(engine, expire_on_commit=False) as db:
        service = SimulationService(db)
        initial = (await db.get(SimulationRun, key)).current_tick
        for i in range(steps):
            frame = replay.frames[i] if replay else {}
            command = (commands or {}).get(i, frame.get("command"))
            if command:
                await DirectorEventService(db).inject_event(
                    run_id=key, **translate(command, branch.ids)
                )
            intents = [_restore(raw, branch.ids) for raw in frame["intents"]] if replay else None
            recorded = []
            token = intent_recording.set(recorded)
            try:
                result = await service.run_tick(key, intents=intents)
            finally:
                intent_recording.reset(token)
            trial.frames.append(
                dict(command=command, intents=translate([asdict(a) for a in recorded[0]], inverse))
            )
            agents = await db.scalars(
                select(Agent).where(Agent.run_id == key).execution_options(populate_existing=True)
            )
            state = [(a.id, a.current_location_id, a.current_goal, a.status) for a in agents]
            relations = await db.scalars(
                select(Relationship)
                .where(Relationship.run_id == key)
                .execution_options(populate_existing=True)
            )
            state.extend(
                (r.agent_id, r.other_agent_id, r.trust, r.familiarity, r.affinity)
                for r in relations
            )
            outcomes = [
                (
                    a.action_type,
                    a.accepted,
                    a.reason,
                    *[
                        a.event_payload.get(k)
                        for k in (
                            "agent_id",
                            "target_agent_id",
                            "location_id",
                            "to_location_id",
                            "message",
                        )
                    ],
                )
                for a in result.accepted + result.rejected
            ]
            run = await db.get(SimulationRun, key, populate_existing=True)
            effects = translate(run.metadata_json.get("world_effects", {}), inverse)
            trial.timeline.append(
                dict(
                    tick=result.tick_no,
                    rules=_hash([effects]),
                    events=_hash(translate([list(v) for v in outcomes], inverse)),
                    state=_hash(translate([list(v) for v in state], inverse)),
                    rejected=len(result.rejected),
                )
            )
            if until_tick is not None and result.tick_no >= until_tick:
                break
        if until_tick is not None and trial.timeline[-1]["tick"] != until_tick:
            raise ValueError("Target tick unreachable at this step size or step limit")
        events = list(
            await db.scalars(select(Event).where(Event.run_id == key).order_by(Event.tick_no))
        )
        growth = list(
            await db.scalars(
                select(AgentGrowth).where(AgentGrowth.run_id == key, AgentGrowth.tick_no > initial)
            )
        )
        trial.scores = metrics(
            [e for e in events if e.tick_no > initial], growth, branch.ids.get(subject, subject)
        )
        memories = await db.scalars(select(Memory).where(Memory.run_id == key))
        trial.scores.update(disclosure_audit(events, memories, initial))
    trial.seconds = round(perf_counter() - start, 3)
    return trial


def compare(left, right):
    if left.checkpoint != right.checkpoint or len(left.timeline) != len(right.timeline):
        raise ValueError("Unpaired trials")
    changes = [
        dict(
            step=i,
            left_tick=a["tick"],
            right_tick=b["tick"],
            fields=sorted(k for k in a if a[k] != b[k]),
        )
        for i, (a, b) in enumerate(zip(left.timeline, right.timeline, strict=True))
        if a != b
    ]
    return dict(
        checkpoint=left.checkpoint,
        versions=[left.version, right.version],
        changes=changes,
        metrics={
            k: [left.scores.get(k), right.scores.get(k)]
            for k in sorted(left.scores.keys() | right.scores.keys())
        },
        seconds=[left.seconds, right.seconds],
    )
