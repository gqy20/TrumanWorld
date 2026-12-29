"""把 API 快照投影为仅包含渲染所需字段的本地场景计划。"""

import json
import math
import re
from collections import Counter
from functools import cache
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures/narrative.json"
MAP = Path(__file__).resolve().parents[2] / "scenarios/narrative_world/map/world-map.json"
VISUALS = {
    "home": "home.row",
    "cafe": "cafe.corner",
    "shop": "mall.harbor",
    "bachelor-apt": "home.central",
    "hospital": "clinic.corner",
    "office": "office.midrise",
    "plaza": "civic.clock",
}


def add_resident_cast(characters, folder):
    path = folder / "StudioCast/ordinary.json"
    if path.is_file():
        extra = json.loads(path.read_text(encoding="utf-8"))
        allowed = {f"resident-{i:02d}" for i in range(1, 25)}
        if not extra.keys() <= allowed or any(
            row["clips"].keys() != characters["alice"]["clips"].keys() for row in extra.values()
        ):
            raise ValueError("Invalid resident cast")
        characters.update(extra)


def centimeters(position):
    if (
        not isinstance(position, list)
        or len(position) != 3
        or not all(
            type(v) in (int, float) and math.isfinite(v) and abs(v) < 10000 for v in position
        )
    ):
        raise ValueError(f"无效米制坐标: {position}")
    x, y, z = position
    return [round(-100 * z, 3), round(100 * x, 3), round(100 * y, 3)]


def index(rows):
    result = {}
    for row in rows:
        key = row["id"]
        if (
            not isinstance(key, str)
            or not key
            or not key.isprintable()
            or len(key) > 160
            or key in result
        ):
            raise ValueError(f"无效或重复 ID: {key!r}")
        result[key] = row
    return result


@cache
def town_layout():
    return json.loads(MAP.with_name("ue-layout.json").read_text(encoding="utf-8"))


def add_layout(scene, models, layout):
    if scene["map_id"] != layout["map_id"]:
        raise ValueError("UE 布局与地图不匹配")
    for row in scene["items"]:
        if row["kind"] == "place" and row["asset"] in layout["display_offsets"]:
            row["display_offset"] = centimeters(layout["display_offsets"][row["asset"]])
    if "garden_mesh" not in scene:
        return
    scene["stall"] = centimeters(layout["stall"])
    scene["tree_belt"] = [dict(position=centimeters(p)) for p in layout["tree_belt"]]
    scene["backlots"] = []
    for key, lot in index(layout["backlots"]).items():
        height = lot["height_cm"]
        if type(height) is not int or not 0 < height <= 2000:
            raise ValueError(f"{key}: 无效建筑高度")
        yaw = lot.get("yaw", 180)
        if type(yaw) is not int or yaw not in (0, 180):
            raise ValueError(f"{key}: 无效后街朝向")
        mesh = models.get("demo." + lot["demo"])
        if mesh is None and "asset" in lot:
            mesh = models[lot["asset"]]
        if mesh and mesh.startswith("/Game/Generated/Automation/LOD/Classic_"):
            scene["backlots"].append(
                dict(id=key, mesh=mesh, position=centimeters(lot["position"]), height_cm=height, yaw=yaw)
            )


def add_cafe(scene, snapshot, world, characters, meshes):
    cafes = [i for i in scene["items"] if i["kind"] == "place" and i["interior"]]
    if len(cafes) != 1:
        raise ValueError("expected one cafe")
    place = cafes[0]
    x, y, _ = place["position"]
    zones = {
        z["id"]: centimeters(z["position"]) for z in world["zones"] if z["location_id"] == "cafe"
    }
    objects = {o["id"]: o["zone_id"] for o in world["interactables"] if o["zone_id"] in zones}
    slots = {}
    for s in world["interaction_slots"]:
        if s["object_id"] not in objects:
            continue
        # Display offsets in cm. The two nearest simulation anchors are only 33 cm apart.
        dx, dy, yaw = {
            "slot:cafe:center-chair:sit": (60, -90, 180),
            "slot:cafe:window-chair:sit": (60, -310, 0),
            "slot:cafe:coffee-counter:queue-1": (-35, 136, -35),
            "slot:cafe:coffee-counter:queue-2": (-110, 45, -35),
            "slot:cafe:coffee-counter:service": (60, 175, 0),
        }[s["id"]]
        slots[s["id"]] = dict(
            id=s["id"],
            zone=objects[s["object_id"]],
            kind=s["kind"],
            position=[x + dx, y + dy, 3],
            yaw=yaw,
            owner="",
        )
    people = {i["id"]: i for i in scene["items"] if i["kind"] == "agent"}
    agents = index(snapshot["agents"])
    assigned = set()

    def assign(slot, key, claim):
        if key not in people or key in assigned or slot["owner"]:
            raise ValueError(f"invalid cafe occupancy: {key}")
        assigned.add(key)
        if claim:
            slot["owner"] = key
        agent = agents[key]
        if (agent.get("movement") or {}).get("state") or (agent.get("activity") or {}).get(
            "status"
        ) == "paused":
            return
        row = people[key]
        action = {"service": "use_object", "sit": "sit", "queue": "queue"}[slot["kind"]]
        pos = slot["position"].copy()
        if action == "sit":
            pos[2] -= 32
        row.update(
            seated=action == "sit",
            logical_position=row["position"],
            position=pos,
            offset=0,
            yaw=slot["yaw"],
            action=action,
            clip=characters[row["asset"]]["clips"][action],
        )

    waiting = []
    for state in snapshot.get("object_states", []):
        slot = slots.get(state["resource_id"])
        if slot is None:
            continue
        for key in state["occupant_agent_ids"]:
            assign(slot, key, True)
        if slot["kind"] == "service":
            waiting = state["queue_agent_ids"]
    queue = [
        s
        for s in sorted(slots.values(), key=lambda s: s["id"])
        if s["kind"] == "queue" and not s["owner"]
    ]
    for slot, key in zip(queue, (k for k in waiting if k not in assigned)):
        assign(slot, key, False)
    scene["cafe"] = dict(meshes=meshes, slots=list(slots.values()), entrance=zones["cafe.entrance"])


def public_label(value, limit=40):
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split())[:limit]
    return text if text.isprintable() else ""


def public_society(snapshot, agents, locations):
    """INT-016. Never copy nested accounts, votes or decision payloads wholesale."""
    source = snapshot.get("town_society")
    run = snapshot["run"]["id"]

    def visible(row):
        return (isinstance(row, dict) and row.get("visibility", "public") == "public"
                and row.get("run_id", run) == run)

    if not visible(source) or not source:
        return None

    def rows(parent, group, *, numbers=(), labels=(), people=(), nested=None):
        result = []
        seen = set()
        entries = parent.get(group)
        if not isinstance(entries, list):
            return result
        for row in entries:
            if not visible(row):
                continue
            key = row.get("id")
            if (not isinstance(key, str) or not 0 < len(key) <= 320
                    or not key.isprintable() or key in seen):
                continue
            if group in ("residents", "positions", "members") and key not in agents:
                continue
            seen.add(key)
            item = {"id": key}
            for field in numbers:
                value = row.get(field)
                # UE JSON stores numbers as doubles. Keep cents exact and never coerce booleans.
                if type(value) is not int or abs(value) >= 2**53:
                    continue
                if value < 0 and field not in ("balance", "cash", "x", "y"):
                    continue
                if field == "closing_hour" and value > 24:
                    continue
                item[field] = value
            for field in labels:
                if isinstance(row.get(field), str):
                    item[field] = public_label(row[field], 160)
            for field in people:
                employer = group == "contracts" and field == "from_id" and item.get("kind") == "employment"
                if isinstance(row.get(field), str) and row[field] in (business_ids if employer else agents):
                    item[field] = row[field]
            if group in ("businesses", "projects") and isinstance(row.get("location_id"), str):
                if row["location_id"] in locations:
                    item["location_id"] = row["location_id"]
            if group == "projects":
                if (
                    key not in ("terrace", "yard", "square")
                    or "location_id" not in item
                    or "proposer_id" not in item
                    or item.get("status")
                    not in (
                        "proposed",
                        "revised",
                        "approved",
                        "building",
                        "active",
                        "stored",
                        "rejected",
                        "removed",
                    )
                ):
                    continue
                if item.get("site", 0) not in (0, 1):
                    continue
                if "source" in item and item["source"] not in ("llm", "heuristic"):
                    item.pop("source")
                users = row.get("users")
                item["users"] = (
                    list(
                        dict.fromkeys(
                            who
                            for who in users
                            if isinstance(who, str) and who in agents
                        )
                    )[:2]
                    if isinstance(users, list)
                    else []
                )
                item.setdefault("worker_id", "")
            if nested:
                child, fields = nested
                item[child] = rows(row, child, labels=fields)
            result.append(item)
        return result

    businesses = rows(
        source,
        "businesses",
        labels=("name",),
        numbers=(
            "balance",
            "price",
            "stock",
            "sales",
            "costs",
            "wages",
            "arrears",
            "closing_hour",
            "visitors",
            "served",
            "lost",
            "wait_minutes",
            "outdoor_sales",
            "meal_sales",
        ),
    )
    business_ids = {row["id"] for row in businesses}
    projects = rows(
        source,
        "projects",
        labels=("name", "rights", "reason", "status", "source", "decision"),
        numbers=(
            "x",
            "y",
            "width",
            "site",
            "complaints",
            "moves",
            "depth",
            "clearance",
            "seats",
            "visits",
            "until",
            "cost",
            "labor",
            "paid",
            "support",
            "oppose",
            "abstain",
            "changed",
        ),
        people=("proposer_id", "worker_id"),
        nested=("positions", ("stance", "reason")),
    )
    return dict(
        **({"projects": projects} if isinstance(source.get("projects"), list) else {}),
        residents=rows(
            source, "residents", labels=("tier",), numbers=("cash", "income", "spent", "arrears")
        ),
        businesses=businesses,
        issues=rows(
            source,
            "issues",
            labels=("title", "status", "result"),
            people=("proposer_id",),
            numbers=("support", "oppose", "abstain", "deadline"),
            nested=("positions", ("stance", "reason")),
        ),
        contracts=rows(
            source,
            "contracts",
            labels=("kind", "status"),
            people=("from_id", "to_id"),
            numbers=("amount", "due", "compensation"),
        ),
        organizations=rows(
            source,
            "organizations",
            labels=("name", "goal"),
            numbers=("balance",),
            nested=("members", ("role",)),
        ),
    )


def outdoor_actions(scene):
    # Authored contact points on the three fixed assets. Never use an arbitrary mesh or world
    # position from the network. Interior reservations and travelling actors keep priority.
    anchors = {
        "terrace": ((725, 175), [(725, 92, 0), (725, 258, 180)]),
        "square": ((-275, 425), [(-242, 391, -90), (-242, 459, -90)]),
        "yard": ((625, -875), []),
    }
    by_id = {row["id"]: row for row in scene["items"] if row["kind"] == "agent"}
    for p in scene.get("town_society", {}).get("projects", []):
        (x, y), seats = anchors[p["id"]]
        if p.get("site") == 1:
            dx, dy = (0, -100) if p["id"] == "square" else (100, 0)
            x, y = x + dx, y + dy
            seats = [(sx + dx, sy + dy, yaw) for sx, sy, yaw in seats]
        building = p["status"] == "building"
        if building:
            targets = [(p["worker_id"], (x - 135, y, -90))]
        elif p["status"] == "active":
            targets = list(zip(p["users"], seats, strict=False))
        else:
            continue
        for i, (who, (px, py, yaw)) in enumerate(targets):
            row = by_id.get(who)
            if (
                not row
                or row.get("current_location_id") != p["location_id"]
                or row["paused"]
                or row["action"] == "walk"
                or row.get("resource_id")
                or row.get("seated")
            ):
                continue
            action = (
                ("carry" if "carry" in row["clips"] else "use_object")
                if building
                else "sit"
            )
            if action not in row["clips"]:
                continue
            row.update(
                position=[px, py, 3 if building else -29],
                offset=0,
                yaw=yaw,
                action=action,
                clip=row["clips"][action],
                seated=not building,
                resource_id=f"project:{p['id']}:{i}",
                interaction=action,
                location_id="",
            )
            row.pop("face_peer", None)
            if building:
                row.update(
                    intent="build",
                    interaction_id="project:" + p["id"],
                    activity_label="布置" + p.get("name", "设施"),
                )
                row.pop("upper_clip", None)


def public_window(snapshot):
    # Legacy world snapshots omit visibility on their already-public events.
    return [
        e for e in snapshot.get("recent_events", [])
        if isinstance(e, dict) and e.get("visibility", "public") == "public"
    ]


def public_speech(events, tick_limit, agents):
    """Keep public turns across conversations independently of the active camera story."""
    turns = {}
    for event in events:
        if event.get("event_type") != "speech":
            continue
        key, tick = event.get("id"), event.get("tick_no")
        actor, target = event.get("actor_agent_id"), event.get("target_agent_id")
        payload = event.get("payload")
        if (
            not isinstance(key, str)
            or not 0 < len(key) <= 320
            or not key.isprintable()
            or key in turns
            or type(tick) is not int
            or not 0 <= tick <= tick_limit
            or not isinstance(actor, str)
            or actor not in agents
            or not isinstance(payload, dict)
        ):
            continue
        if text := public_label(payload.get("message"), 160):
            conversation = payload.get("conversation_id")
            if not (
                isinstance(conversation, str) and len(conversation) <= 320 and conversation.isprintable()
            ):
                conversation = ""
            turns[key] = dict(
                event_id=key,
                conversation_id=conversation,
                actor_id=actor,
                target_id=target if isinstance(target, str) and target in agents else "",
                message=text,
                tick=tick,
            )
    return sorted(turns.values(), key=lambda row: row["tick"], reverse=True)[:32]


ACTIVITY_LABELS = {
    "work": "工作中", "rest": "休息中", "listen": "倾听中", "speech": "交谈中",
    "prepare_meal": "备餐中", "relax_at_home": "居家休息", "sit_in_plaza": "广场小坐",
    "order_coffee": "点咖啡", "drink_coffee": "喝咖啡", "plaza_jog": "慢跑中",
    "drink": "喝咖啡", "read": "阅读中", "read_book": "阅读中", "talk": "交谈中",
    "phone": "通话中", "sit": "入座", "wait": "等候中", "queue": "排队中",
    "run": "跑步中", "sleep": "睡眠中", "wave": "打招呼", "carry": "搬运中",
}


REACTIONS = {
    "move_rejected": "行动受阻", "talk_rejected": "交谈未果",
    "activity_completed": "已完成", "activity_waiting_for_resource": "等候中",
    "activity_interrupted": "已中断", "start_activity_rejected": "行动受阻",
}


def resident_signals(agent, locations, event, reaction):
    move = agent.get("movement") or {}
    activity = agent.get("activity") or {}
    place = locations.get(agent.get("current_location_id")) or {}
    if place.get("power_outage") is True:
        reaction = "停电"
    elif place.get("closed_by_director") is True:
        reaction = "已停业"
    label = ACTIVITY_LABELS.get(event, "空闲")
    progress = None
    mood = ""
    if move.get("state") == "in_transit":
        destination = locations.get(move.get("to_location_id")) or {}
        name = public_label(destination.get("name"), 12)
        label = "前往" + name if name else "在路上"
        progress = move.get("progress")
    elif activity.get("status") == "waiting_for_resource":
        label = "等待点单" if activity.get("current_action") == "order_coffee" else "排队中"
    elif activity.get("status") == "performing":
        visual = activity.get("visual_state")
        mood = {"surprised": "惊讶", "celebrate": "欢呼", "think": "思考"}.get(visual, "")
        label = (
            ACTIVITY_LABELS.get(activity.get("current_action"))
            or ACTIVITY_LABELS.get(activity.get("activity_type"))
            or ACTIVITY_LABELS.get(visual)
            or mood
            or "活动中"
        )
        progress = activity.get("progress")
    elif move.get("state") == "paused" or activity.get("status") == "paused":
        label = ACTIVITY_LABELS.get(event, "已暂停")
    return dict(
        activity_label=label,
        activity_progress=progress if type(progress) in (float, int) and 0 <= progress <= 1 else -1,
        reaction=reaction,
        public_mood=mood,
    )


def project(snapshot, world, models, characters, cafe_models=None, *, allow_empty=False):
    tick = snapshot["tick"]
    if type(tick) is not int or tick < 0:
        raise ValueError("tick 必须是非负整数")
    if (
        snapshot["scenario_id"] != "narrative_world"
        or snapshot["map_id"] != world["map_id"]
        or snapshot["map_content_hash"] != world["content_hash"]
    ):
        raise ValueError("场景或地图版本不匹配，请重新采集快照")
    run = snapshot["run"]["id"]
    if not isinstance(run, str) or not run or not run.isprintable() or len(run) > 100:
        raise ValueError("无效 run ID")
    navigation = snapshot["navigation"]
    nodes = index(navigation["nodes"])
    entrances = navigation["location_entrances"]
    places = {loc["entrance_node_id"]: loc for loc in world["locations"]}
    locations = index(snapshot["locations"])
    agents = index(snapshot["agents"])
    if (not agents and not allow_empty) or not locations:
        raise ValueError("缺少角色或地点")
    items = []
    for key, loc in locations.items():
        place = places[entrances[key]]
        if loc["location_type"] != place["type"] or entrances[key] not in nodes:
            raise ValueError(f"{key}: 地点类型或入口不匹配")
        asset = VISUALS.get(place["id"], VISUALS[place["type"]])
        items.append(
            dict(
                id=key,
                kind="place",
                name=public_label(loc.get("name")),
                closed_by_director=loc.get("closed_by_director") is True,
                power_outage=loc.get("power_outage") is True,
                interior=cafe_models is not None and place["type"] == "cafe",
                asset=asset,
                mesh=models[asset],
                position=centimeters(place["position"]),
            )
        )
    positions = {key: centimeters(a["position_meters"]) for key, a in agents.items()}
    events = public_window(snapshot)
    current_events, reactions = {}, {}
    for event in events:
        actor, kind = event.get("actor_agent_id"), event.get("event_type")
        if type(event.get("tick_no")) is not int or event["tick_no"] != tick:
            continue
        if not isinstance(actor, str) or not isinstance(kind, str):
            continue
        if kind in ("speech", "listen", "work", "rest"):
            current_events.setdefault(actor, kind)
            payload = event.get("payload")
            impact = payload.get("relationship_impact") if isinstance(payload, dict) else None
            target = event.get("target_agent_id")
            if kind == "speech" and isinstance(impact, dict) and isinstance(target, str):
                delta = impact.get("affinity_delta")
                if impact.get("applied") is True and type(delta) in (int, float) and delta > 0:
                    reactions.setdefault(target, "好感提升")
        elif kind in REACTIONS:
            reactions.setdefault(actor, REACTIONS[kind])
    counts = Counter(map(tuple, positions.values()))
    slots = Counter()
    for key, a in sorted(agents.items()):
        config = a["config_id"]
        appearance = config
        if isinstance(config, str) and config.startswith("resident-"):
            if not key.endswith("-" + config) or not isinstance(a["visual_asset_id"], str):
                raise ValueError(f"{key}: 无效居民身份")
            appearance = a["visual_asset_id"].removeprefix("narrative_world/")
            if config not in characters:
                config = appearance
        if a["visual_asset_id"] != f"narrative_world/{appearance}" or appearance not in characters:
            raise ValueError(f"{key}: 未导入的角色 {appearance}")
        info = characters[config]
        move = a.get("movement") or {}
        action = (a.get("activity") or {}).get("visual_state") or "idle"
        if not isinstance(move, dict) or move.get("state") not in (None, "paused", "in_transit"):
            raise ValueError(f"{key}: 无效移动状态")
        if move.get("state") and not (move["state"] == "paused" and action == "talk"):
            action = "walk" if move["state"] == "in_transit" else "idle"
        if action not in info["clips"]:
            action = "idle"
        pos = tuple(positions[key])
        # 初始快照可能多人同点，偏移只用于展示，保留真实逻辑坐标。
        offset = (slots[pos] - (counts[pos] - 1) / 2) * 140
        slots[pos] += 1
        facing = a.get("facing_radians", 0)
        if type(facing) not in (int, float) or not math.isfinite(facing) or abs(facing) > 1000:
            raise ValueError(f"{key}: 无效朝向")
        current = a.get("current_location_id")
        room = a.get("room_id")
        unit = ""
        if room is not None:
            prefix = f"{current}/"
            if (
                not isinstance(room, str)
                or not room.startswith(prefix)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,24}", room[len(prefix):])
                or not isinstance(current, str)
                or locations.get(current, {}).get("location_type") != "home"
                or move
            ):
                raise ValueError(f"{key}: 无效住宅单元")
            unit = room[len(prefix):]
        items.append(
            dict(
                id=key,
                kind="agent",
                name=public_label(a.get("name")),
                occupation=public_label(a.get("occupation")),
                current_location_id=(
                    current if isinstance(current, str) and current in locations else ""
                ),
                room_id=unit,
                asset=config,
                mesh=info["mesh"],
                position=pos,
                offset=offset,
                yaw=90 - math.degrees(facing),
                action=action,
                clip=info["clips"][action],
                clips=info["clips"],
                paused=move.get("state") == "paused",
                **resident_signals(a, locations, current_events.get(key), reactions.get(key, "")),
            )
        )
    roads = []
    for edge in navigation["edges"]:
        a, b = (nodes[edge[k]] for k in ("from_node_id", "to_node_id"))
        start, end = (centimeters([n["x"], 0, n["y"]]) for n in (a, b))
        if start == end:
            raise ValueError(f"零长道路: {a['id']}")
        roads.append(dict(start=start, end=end))
    scene = dict(
        run=run,
        tick=tick,
        map_id=world["map_id"],
        map_content_hash=world["content_hash"],
        items=items,
        public_speech=public_speech(events, tick, agents),
        roads=roads,
    )
    if society := public_society(snapshot, agents, locations):
        scene["town_society"] = society
    if cafe_models is None and "park.old-oak" in models:
        scene["oak_mesh"] = models["park.old-oak"]
        if "garden.lantern" in models:
            scene["garden_mesh"] = models["garden.lantern"]
            props = ("oak", "shrub", "lamp", "bench", "mailbox", "bike", "car")
            if all("street." + key in models for key in props):
                nature = ("pine", "blossom", "reef", "dunegrass")
                if all("street." + key in models for key in nature):
                    props += nature
                scene["street_props"] = {key: models["street." + key] for key in props}
    if "garden_mesh" in scene:
        scene["demo_assets"] = {k[5:]: v for k, v in models.items() if k.startswith("demo.")}
        if clock := snapshot.get("world_clock"):
            hour, minute = clock["hour"], clock["minute"]
            if type(hour) is not int or not 0 <= hour < 24 or type(minute) is not int or not 0 <= minute < 60:
                raise ValueError("invalid town clock")
            scene["hour"] = hour + minute / 60
    add_layout(scene, models, town_layout())
    if cafe_models is not None:
        add_cafe(scene, snapshot, world, characters, cafe_models)
    elif not allow_empty and "demo_assets" in scene:
        outdoor_actions(scene)
    return scene
