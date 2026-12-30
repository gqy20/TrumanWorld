"""Private checkpoints at committed tick boundaries. Never expose to UE."""

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from uuid import uuid4, uuid5
from sqlalchemy import DateTime, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.scenario.run_snapshot import snapshot_summary
from app.sim.tick_lock import acquire_run_tick_lock
from app.store.models import SimulationRun

RUN = SimulationRun.__table__
TABLES = tuple(
    t
    for t in RUN.metadata.sorted_tables
    if t is RUN or ("run_id" in t.c and t.name not in {"llm_calls", "play_sessions"})
)


@dataclass(frozen=True)
class Checkpoint:
    data: bytes = field(repr=False)
    digest: str

    def read(self):
        if hashlib.sha256(self.data).hexdigest() != self.digest:
            raise ValueError("Checkpoint digest mismatch")
        record = json.loads(self.data)
        if record["version"] != 1 or set(record["rows"]) != {t.name for t in TABLES}:
            raise ValueError("Unsupported checkpoint schema")
        return record["rows"]


async def capture(engine, run_id: str) -> Checkpoint:
    async with acquire_run_tick_lock(engine, run_id), AsyncSession(engine) as session:
        run = await session.get(SimulationRun, run_id)
        if not run or snapshot_summary(run)["status"] != "frozen":
            raise ValueError("Expected verified configuration")
        rows = {}
        for t in TABLES:
            owner = t.c.id if t is RUN else t.c.run_id
            result = await session.execute(select(t).where(owner == run_id).order_by(t.c.id))
            rows[t.name] = [dict(r) for r in result.mappings()]
    data = json.dumps(
        dict(version=1, rows=rows),
        sort_keys=True,
        ensure_ascii=False,
        default=datetime.isoformat,
        allow_nan=False,
    ).encode()
    return Checkpoint(data, hashlib.sha256(data).hexdigest())


def translate(value, ids):
    if isinstance(value, dict):
        return {ids.get(k, k): translate(v, ids) for k, v in value.items()}
    if isinstance(value, list):
        return [translate(v, ids) for v in value]
    if isinstance(value, str):
        return re.sub(r"[^:/|\s]+", lambda m: ids.get(m[0], m[0]), value)
    return value


@dataclass(frozen=True)
class Branch:
    run_id: str
    checkpoint: str
    ids: dict[str, str] = field(repr=False)


async def fork(engine, checkpoint: Checkpoint, *, label: str) -> Branch:
    """Only restore trusted local checkpoints."""
    rows = checkpoint.read()
    parent = rows[RUN.name][0]
    old = parent["id"]
    new = uuid4()
    ids = {old: str(new)}
    if town := parent["metadata"].get("town_society"):
        for suffix in ("-shop", "-office-business", "-shop-hours"):
            ids[old + suffix] = str(new) + suffix
        for issue in town.get("issues", []):
            if issue["id"].startswith(old + "-shop-hours-"):
                ids[issue["id"]] = str(new) + issue["id"][len(old) :]
    for table in TABLES:
        if table is RUN:
            continue
        for row in rows[table.name]:
            key = row["id"]
            if row["run_id"] != old or key in ids:
                raise ValueError("Ambiguous or foreign checkpoint identity")
            ids[key] = (
                str(new) + key[len(old) :]
                if key.startswith(old + "-")
                else str(uuid5(new, table.name + ":" + key))
            )
    async with AsyncSession(engine) as session, session.begin():
        for table in TABLES:
            batch = []
            for row in rows[table.name]:
                if table is RUN:
                    meta = row["metadata"]
                    frozen = meta.pop("run_snapshot")
                    row["metadata"] = {
                        **translate(meta, ids),
                        "run_snapshot": frozen,
                        "branch": {
                            "parent": old,
                            "tick": parent["current_tick"],
                            "checkpoint": checkpoint.digest,
                            "label": label,
                        },
                    }
                    row.update(
                        id=str(new),
                        status="paused",
                        started_at=None,
                        was_running_before_restart=False,
                    )
                for col in table.columns:
                    key = col.name
                    value = row[key]
                    if value is None:
                        continue
                    if isinstance(col.type, DateTime):
                        row[key] = datetime.fromisoformat(value)
                    elif table is RUN:
                        continue
                    elif key == "target_agent_ids" and isinstance(value, str):
                        row[key] = json.dumps(translate(json.loads(value), ids))
                    elif col.foreign_keys or key == "id":
                        if value not in ids:
                            raise ValueError(f"Unresolved reference {table.name}.{key}")
                        row[key] = ids[value]
                    elif (
                        isinstance(value, (dict, list))
                        or key.endswith("_id")
                        or key in {"current_goal", "from_account", "to_account"}
                    ):
                        row[key] = translate(value, ids)
                batch.append(row)
            if batch:
                await session.execute(table.insert(), batch)
        if snapshot_summary(await session.get(SimulationRun, str(new)))["status"] != "frozen":
            raise ValueError("Corrupt frozen configuration")
    return Branch(str(new), checkpoint.digest, ids)
