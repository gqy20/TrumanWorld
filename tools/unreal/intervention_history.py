"""Best-effort projection of run-scoped intervention records for the UE director."""

import http.client
import json
import re


def _project(data, run_id):
    if not isinstance(data, dict) or data.get("run_id") != run_id:
        raise ValueError("Unexpected history run")
    items = data["items"]
    if not isinstance(items, list) or len(items) > 32:
        raise ValueError("Invalid history length")
    result = []
    for row in items:
        if (
            not re.fullmatch("[0-9a-f]{32}", row["id"])
            or row["status"] not in ("active", "cancelled", "expired")
            or row["event_type"] not in ("shutdown", "power_outage")
            or not isinstance(row["location_id"], str)
            or not 0 < len(row["location_id"]) <= 320
            or type(row["start_tick"]) is not int
            or type(row["end_tick"]) is not int
            or not 0 <= row["start_tick"] <= row["end_tick"] <= 2147483647
            or not isinstance(row["reactions"], list)
            or len(row["reactions"]) > 6
        ):
            raise ValueError("Invalid intervention")
        reactions = []
        for reaction in row["reactions"]:
            if (
                reaction["kind"] not in ("location_closed", "power_outage_restriction", "departed")
                or not isinstance(reaction["actor_id"], str)
                or not 0 < len(reaction["actor_id"]) <= 320
                or type(reaction["tick"]) is not int
                or not row["start_tick"] < reaction["tick"] <= row["end_tick"]
            ):
                raise ValueError("Invalid intervention reaction")
            reactions.append({k: reaction[k] for k in ("actor_id", "kind", "tick")})
        keys = ("id", "event_type", "location_id", "start_tick", "end_tick", "status")
        result.append({**{k: row[k] for k in keys}, "reactions": reactions})
    return {"run_id": run_id, "items": result}


def refresh_history(bridge, world):
    conn = bridge.connection(bridge.host, timeout=2)
    try:
        conn.request(
            "GET", bridge.path.removesuffix("/world") + "/director/interventions",
            headers=bridge.world_headers,
        )
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("History unavailable")
        data = _project(json.loads(response.read(512 * 1024)), bridge.run)
        target = bridge.folder / "director_history.json"
        contents = json.dumps(data, ensure_ascii=False)
        if not target.exists() or target.read_text(encoding="utf-8") != contents:
            temp = target.with_suffix(".tmp")
            temp.write_text(contents, encoding="utf-8")
            temp.replace(target)
    except (
        OSError,
        http.client.HTTPException,
        ValueError,
        TypeError,
        KeyError,
        RecursionError,
    ) as exc:
        bridge.event(
            "director.history_unavailable",
            simulation_run_id=bridge.run,
            tick=world["tick"],
            error_type=type(exc).__name__,
        )
    finally:
        conn.close()
