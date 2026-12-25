"""同一 run 连续快照的多帧回放计划。回放秒独立于引擎帧率与仿真 tick。"""

import math
from copy import deepcopy

from snapshot import index, project

LANE_Y = {"alice": 5.2, "bob": 5.8}  # 海湾路北侧双人行道，相遇时并肩而不错位
# 合成相遇脚本：秒、alice_x、bob_x、状态。这是演示数据，不是真实历史事件。
ENCOUNTER = [
    (0.0, -7.0, 6.0, "walk"),
    (3.0, -1.2, 1.2, "talk"),
    (8.0, -1.2, 1.2, "talk"),
    (11.0, 1.5, -1.5, "walk"),
    (14.0, 5.0, -6.0, "idle"),
]


def encounter(base):
    if not isinstance(base, dict) or not base.get("agents"):
        raise ValueError("缺少居民")
    frames = []
    for tick, (seconds, alice_x, bob_x, state) in enumerate(ENCOUNTER):
        frame = deepcopy(base)
        frame["tick"] = base["tick"] + tick
        for agent in frame["agents"]:
            config = agent["config_id"]
            if config not in LANE_Y:
                continue
            if state == "talk":
                agent["movement"] = {"state": "paused"}
                agent["activity"] = {"visual_state": "talk"}
            elif state == "walk":
                agent["movement"] = {"state": "in_transit"}
                agent["activity"] = {"visual_state": "walk"}
            else:
                agent["movement"] = None
                agent["activity"] = {"visual_state": "idle"}
            agent["position_meters"] = [
                alice_x if config == "alice" else bob_x,
                0.0,
                LANE_Y[config],
            ]
            agent["facing_radians"] = 0.0 if config == "alice" else math.pi
        frames.append({"seconds": seconds, "snapshot": frame})
    return frames


def timeline(frames, world, models, characters):
    if not isinstance(frames, list) or not 2 <= len(frames) <= 10000:
        raise ValueError("回放需要 2 至 10000 帧")
    tracks = []
    warnings = []
    signature = None
    scene = None
    for number, frame in enumerate(frames):
        if not isinstance(frame, dict) or "snapshot" not in frame:
            raise ValueError(f"frame={number}: 缺少 snapshot")
        seconds = frame["seconds"]
        if (
            type(seconds) not in (int, float)
            or not math.isfinite(seconds)
            or not 0 <= seconds <= 86400
        ):
            raise ValueError(f"frame={number}: 无效回放秒 {seconds!r}")
        if not tracks:
            if seconds != 0:
                raise ValueError("首帧回放秒必须为 0")
        elif seconds <= tracks[-1]["seconds"]:
            raise ValueError(f"frame={number}: 回放秒必须严格递增")
        plan = project(frame["snapshot"], world, models, characters)
        if tracks and plan["tick"] <= tracks[-1]["tick"]:
            raise ValueError(f"frame={number}: tick 必须严格递增")
        residents = index([item for item in plan["items"] if item["kind"] == "agent"])
        current = (
            plan["run"],
            sorted((tuple(r["start"]), tuple(r["end"])) for r in plan["roads"]),
            sorted((i["id"], i["mesh"]) for i in plan["items"] if i["kind"] == "place"),
            sorted((k, v["mesh"]) for k, v in residents.items()),
        )
        if signature is None:
            signature = current
            scene = plan
        elif current != signature:
            raise ValueError(
                f"frame={number} tick={plan['tick']}: Run、路网、地点或居民集合发生变化"
            )
        raw = index(frame["snapshot"]["agents"])
        entry = {"seconds": seconds, "tick": plan["tick"], "agents": {}}
        for key, row in residents.items():
            action = row["action"]
            clip = row["clip"]
            # 移动暂停不等于冻结：交谈中的居民保持交谈动作。
            if row["paused"] and (raw[key].get("activity") or {}).get("visual_state") == "talk":
                action = "talk"
                clip = characters[row["asset"]]["clips"]["talk"]
            position = list(row["position"])
            position[1] += row["offset"]
            entry["agents"][key] = {
                "position": [round(v, 3) for v in position],
                "yaw": row["yaw"],
                "action": action,
                "clip": clip,
                "paused": row["paused"],
            }
        if tracks:
            span = seconds - tracks[-1]["seconds"]
            for key, state in entry["agents"].items():
                previous = tracks[-1]["agents"][key]
                dx = state["position"][0] - previous["position"][0]
                dy = state["position"][1] - previous["position"][1]
                distance = math.dist(previous["position"], state["position"])
                # 只有两端都暂停时位移才非法：从暂停帧恢复移动是合法的。
                if previous["paused"] and state["paused"] and distance > 0.1:
                    raise ValueError(f"frame={number} id={key}: 暂停期间位移 {distance:.2f} cm")
                speed = distance / span
                if speed > 1000:
                    warnings.append(
                        {"id": key, "tick": entry["tick"], "speed_cm_s": round(speed, 2)}
                    )
                if distance > 0.1:
                    previous["yaw"] = round(math.degrees(math.atan2(dy, dx)), 3)
        tracks.append(entry)
    scene["frames"] = tracks
    return scene, warnings
