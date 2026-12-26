"""Check the six-resident Live demo against packaged UE StateTree and animation traces."""

import argparse
import json
from collections import Counter
from pathlib import Path

from director_benchmark import events


def verify_residents(rows):
    published = {}
    applied, acknowledged, residents, animated = set(), set(), set(), set()
    actions = set()
    motions = Counter()
    simulation = automation = None
    done = False
    for row in rows:
        automation = automation or row["automation_run_id"]
        if done or not automation or row["automation_run_id"] != automation:
            raise ValueError("Mixed automation runs")
        event, code = row["event"], row.get("code")
        if code in ("TW_PATH_BLOCKED", "TW_ROOM_BLOCKED"):
            raise ValueError(
                f"Blocked resident at tick {row.get('tick')}: {row.get('agent_id')}"
            )
        if event == "run.end":
            done = row["ok"] is True
        if event not in ("live.published", "live.acknowledged") and code not in (
            "TW_LIVE_APPLIED",
            "TW_STATE_TREE",
            "TW_MOTION",
        ):
            continue
        simulation = simulation or row["simulation_run_id"]
        if not simulation or simulation != row["simulation_run_id"]:
            raise ValueError("Mixed simulation runs")
        key = row["request_id"], row["tick"]
        if event == "live.published":
            agents = row.get("residents")
            if not isinstance(agents, dict) or len(agents) != 6:
                raise ValueError(f"Expected six public resident projections at {key}")
            if not key[0] or key in published:
                raise ValueError(f"Missing or duplicated request at {key}")
            if row["http_status"] != 200 or row.get("request_id_match") is not True:
                raise ValueError(f"Missing backend request confirmation at {key}")
            if residents and agents.keys() != residents:
                raise ValueError(f"Resident IDs changed at {key}")
            residents.update(agents)
            published[key] = agents
            continue
        if key not in published:
            raise ValueError(f"No matching publication at {key}")
        if event == "live.acknowledged":
            acknowledged.add(key)
        elif code == "TW_LIVE_APPLIED":
            if row["agents"] != len(residents):
                raise ValueError(f"UE resident count mismatch at {key}")
            applied.add(key)
        else:
            agent = row["agent_id"]
            if agent not in residents:
                raise ValueError(f"Unknown resident {agent} at {key}")
            if code == "TW_MOTION":
                animated.add(agent)
                if row["from"] != "None" and row["from"] != row["to"]:
                    motions[row["to"]] += 1
                continue
            expected = published[key][agent]
            for field in ("intent", "interaction_id", "location_id"):
                if row.get(field, "") != expected[field]:
                    raise ValueError(f"UE {field} mismatch for {agent} at {key}")
            # StateTree emits on phase entry, not on every poll or speaker change.
            if row.get("interaction_id") and (
                row["phase"] == "Perform"
                or (row["phase"] == "Approach" and row["intent"] == "move")
            ):
                actions.add((agent, row["interaction_id"], row["intent"]))
    if not done or len({tick for _, tick in applied}) < 2 or applied != acknowledged:
        raise ValueError(
            "Expected a successful demo with advancing, acknowledged UE frames"
        )
    if (
        not motions
        or published.keys() - applied
        or animated != residents
        or {a[0] for a in actions} != residents
    ):
        raise ValueError(
            "Missing UE frame, motion or executed interaction for a resident"
        )
    return {
        "simulation_run_id": simulation,
        "frames": len(applied),
        "residents": len(residents),
        "matched_actions": Counter(intent for _, _, intent in actions),
        "motion_transitions": motions,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="Packaged Live run directory")
    args = parser.parse_args()
    try:
        print(json.dumps(verify_residents(events(args.run)), sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
