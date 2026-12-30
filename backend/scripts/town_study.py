"""Audit an isolated crossday study from local public frames and metering receipts."""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
from datetime import datetime, timedelta
from hashlib import sha256
from itertools import pairwise
import json
from math import comb
from pathlib import Path
from random import Random
import sqlite3
from statistics import mean
from uuid import UUID

from app.agent.replanning import CAFE_MEETING
from app.experiments.contacts import Contacts
from app.sim.shared_topics import QUESTIONS
from app.sim.social import CONFIRM, REUNION, TOMORROW
from app.sim.town_deliberation import SITES
from scripts.town_api import MODEL
from scripts.town_trial import summarize, trial_dir

SEEDS = (11, 23, 37, 53, 67, 83, 97, 109, 127, 149, 173, 197)
FULL = (11, 67, 127, 197)
REPLICATION = (211, 223, 227, 229, 233, 239, 241, 251, 257, 263, 269, 271)
ARMS = {
    "before": "hybrid",
    "after": "hybrid",
    "blind": "hybrid",
    "offline": "offline",
    "full": "full",
}
COST_SCALE = 1_000_000_000


def require(ok, message):
    if not ok:
        raise ValueError(message)


def paired(pairs, key, denominator=None):
    """Each seed contributes one difference. Ties stay in the interval and leave the sign test."""
    diffs = []
    omitted = []
    for seed, left, right in pairs:
        if (
            not left
            or not right
            or (denominator and not (left[denominator] and right[denominator]))
        ):
            omitted.append(seed)
            continue

        def score(row):
            return 100 * row[key] / row[denominator] if denominator else row[key]

        diffs.append(score(right) - score(left))
    result = dict(n=len(diffs), omitted=omitted)
    if not diffs:
        return result
    rng = Random(42)
    samples = sorted(sum(rng.choices(diffs, k=len(diffs))) / len(diffs) for _ in range(20_000))
    plus = sum(v > 0 for v in diffs)
    minus = sum(v < 0 for v in diffs)
    n = plus + minus
    p = min(1, 2 * sum(comb(n, k) for k in range(min(plus, minus) + 1)) / (2**n))
    return dict(
        **result,
        mean=round(mean(diffs), 4),
        ci95=[round(samples[500], 4), round(samples[19499], 4)],
        higher=plus,
        lower=minus,
        ties=len(diffs) - n,
        sign_p=round(p, 6),
    )


def ledger(directory, remaining, hashes, writer, approvals=None):
    path = directory / "budget.jsonl"
    starts, ends = {}, {}
    raw = path.read_bytes() if path.exists() else b""
    stats = Counter()
    for line in raw.splitlines():
        row = json.loads(line)
        if "request" not in row:
            if row.get("status") in ("budget", "circuit_open"):
                stats["skipped"] += 1
            if row.get("status") == "cooldown":
                stats["cooldowns"] += 1
            continue
        key = row["request"]
        require(type(key) is int and key > 0, "Invalid request id")
        dest = starts if "reserved" in row else ends
        require(key not in dest, f"Duplicate log entry {key}")
        dest[key] = row
    require(ends.keys() <= starts.keys(), f"Unreserved result in {directory.name}")
    for key, request in starts.items():
        response = ends.get(key, {})
        require(request["model"] == MODEL and key in remaining, f"Unexpected request {key}")
        require(
            not response
            or (request["topic"], request["tick"]) == (response["topic"], response["tick"]),
            f"Crossed request {key}",
        )
        held, peak = remaining.pop(key)
        require(
            held == request["reserved"] and peak == response.get("peak"),
            f"Unreconciled charge {key}",
        )
        digest = response.get("response_hash", "")
        require(
            not digest or (len(digest) == 64 and set(digest) <= set("0123456789abcdef")),
            f"Invalid response digest {key}",
        )
        require(
            not response.get("accepted") or (peak is not None and response.get("status") == 200),
            f"Unmetered acceptance {key}",
        )
        stamp = datetime.fromisoformat(request["utc"])
        require(
            stamp.utcoffset() == timedelta(0)
            and (
                request["topic"] in SITES
                or request["topic"]
                in {"reactor", "planner", "reflector", "hours", "ballot", "petition", "review_vote"}
            )
            and type(request["tick"]) is int
            and (
                not response or response["status"] == "transport" or type(response["status"]) is int
            )
            and type(response.get("latency_ms", 0)) is int,
            f"Invalid request metadata {key}",
        )
        if peak is not None:
            require(
                all(
                    type(response[k]) is int and response[k] >= 0
                    for k in ("input", "cached", "written", "output")
                ),
                f"Invalid counts {key}",
            )
            actual = (
                (response["input"] + response["written"]) * 300
                + response["cached"] * 6
                + response["output"] * 1200
            )
            on_peak = stamp.weekday() < 5 and (1 <= stamp.hour < 4 or 6 <= stamp.hour < 10)
            require(
                peak == actual and response["estimate"] == (peak if on_peak else peak // 2),
                f"Invalid usage {key}",
            )
            stats["metered"] += 1
            for field in ("input", "cached", "written", "output", "estimate", "peak"):
                stats[field] += response[field]
            if digest:
                stats["duplicates"] += int(digest in hashes)
                hashes.add(digest)
                stats["digests"] += 1
        else:
            stats["retained"] += held
        stats["accepted"] += bool(response.get("accepted"))
        stats["transport"] += response.get("status") == "transport"
        stats["rejected"] += peak is not None and not response.get("accepted")
        stats["unknown"] += not response
        stats["calls"] += 1
        topic = request["topic"]
        if topic == "reactor" and response.get("accepted"):
            stats["reactor_accepted"] += 1
        if approvals is not None and topic == "reactor" and response.get("accepted"):
            ident = request["tick"], response["role"], response["action"]
            require(ident not in approvals, f"Ambiguous decision {key}")
            approvals[ident] = key
        stats[topic if topic in ("planner", "reflector", "reactor") else "civic"] += 1
        if topic == "reflector" and request["tick"] < 1152 and response.get("accepted"):
            stats["valid_nights"] += 1
        writer.writerow(
            [
                directory.name,
                key,
                request["utc"],
                request["tick"],
                topic,
                response.get("status", "unknown"),
                int(bool(response.get("accepted"))),
                digest,
                *[
                    response.get(k)
                    for k in ("input", "cached", "written", "output", "latency_ms", "estimate")
                ],
                held if peak is None else peak,
            ]
        )
    return {
        k: stats[k]
        for k in (
            "calls",
            "metered",
            "accepted",
            "transport",
            "rejected",
            "unknown",
            "cooldowns",
            "skipped",
            "planner",
            "reflector",
            "reactor",
            "reactor_accepted",
            "civic",
            "valid_nights",
            "input",
            "cached",
            "written",
            "output",
            "estimate",
            "peak",
            "retained",
            "digests",
            "duplicates",
        )
    } | {"ledger_sha256": sha256(raw).hexdigest() if raw else ""}


def focus(result):
    groups = Counter()
    for row in result["memories"]:
        if row["tier"] != "core" or row["type"] != "daily_plan":
            continue
        for goal, counts in row.get("focus", {}).items():
            for key in ("plans", "scheduled", "observed"):
                groups[key] += counts[key]
                groups[f"{goal}_{key}"] += counts[key]
    return {
        ("focus_" if prefix else "") + prefix + key: groups[prefix + key]
        for prefix in ("", "wander_", "socialize_", "rest_")
        for key in ("plans", "scheduled", "observed")
    }


def outing_counts(speech, start, end):
    groups = defaultdict(dict)
    for row in speech:
        key = row["payload"].get("outing_id")
        if key:
            groups[key][row["id"]] = row
    due = met = confirmed = 0
    for key, rows in groups.items():
        invite = rows.get(key)
        if not invite or invite["payload"]["message"] != TOMORROW:
            continue
        a, b = invite["actor_agent_id"], invite["target_agent_id"]
        confirmation = next(
            (
                e
                for e in rows.values()
                if e["payload"]["message"] == CONFIRM
                and (e["actor_agent_id"], e["target_agent_id"]) == (b, a)
                and e["tick_no"] > invite["tick_no"]
            ),
            None,
        )
        if not confirmation:
            continue
        confirmed += 1
        morning = (start + timedelta(minutes=confirmation["tick_no"] * 5, days=1)).replace(
            hour=6, minute=0
        )
        if end < morning + timedelta(hours=6):
            continue
        due += 1
        met += any(
            e["payload"]["message"] in (REUNION, CAFE_MEETING)
            and {e["actor_agent_id"], e["target_agent_id"]} == {a, b}
            and morning
            <= start + timedelta(minutes=5 * e["tick_no"])
            < morning + timedelta(hours=6)
            and e.get("onsite")
            for e in rows.values()
        )
    return dict(confirmed=confirmed, due=due, met=met)


LONG_CHATS = ("alternating", "single_switch", "multiparty", "unaddressed")


def long_chat_kind(turns):
    """Partition the existing three-plus metric in public speech order."""
    if any(not a or not b or a == b for _, a, b, _ in turns):
        return "unaddressed"
    if len({person for _, a, b, _ in turns for person in (a, b)}) > 2:
        return "multiparty"
    speakers = (a for _, a, _, _ in turns)
    if sum(a != b for a, b in pairwise(speakers)) >= 2:
        return "alternating"
    return "single_switch"


def topic_counts(dialogues):
    # The public feed omits private learning records. Verify two speakers in the same conversation.
    sources, reviews, answered = set(), set(), set()
    for turns in dialogues.values():
        members = frozenset(person for _, a, b, _ in turns for person in (a, b))
        if len(members) != 2 or None in members:
            continue
        for day in {d for d, *_ in turns}:
            if {a for d, a, _, _ in turns if d == day} != members:
                continue
            for d, _, _, message in turns:
                if d == day and "昨天" not in message:
                    sources.update((day, members, word) for word in QUESTIONS if word in message)
    for turns in dialogues.values():
        for i, (day, actor, peer, message) in enumerate(turns):
            if "昨天" not in message or message in (REUNION, CAFE_MEETING):
                continue
            pair = frozenset((actor, peer))
            if any((day - 1, pair, word) in sources and word in message for word in QUESTIONS):
                reviews.add((day, pair))
                if any(d == day and a == peer and b == actor for d, a, b, _ in turns[i + 1 :]):
                    answered.add((day, pair))
    return dict(continued=len(reviews), replied=len(answered))


def household_roster(initial):
    homes = {}
    for actor in initial["agents"]:
        if unit := actor.get("room_id"):
            building = actor["current_location_id"]
            require(unit.startswith(building + "/"), "Invalid initial room")
            homes[actor["config_id"]] = unit.removeprefix(initial["run"]["id"] + "-")
    require(len(homes) == 29 and len(set(homes.values())) == 16, "Missing household roster")
    return homes


def next_frame(previous, now):
    step = previous + timedelta(minutes=5)
    if now == step:
        return True
    # An active trip or activity can postpone the 23:00 sleep jump.
    return (step.hour >= 23 or step.hour < 6) and now == step.replace(hour=6, minute=0) + timedelta(
        days=int(step.hour >= 23)
    )


def link_decision(category, event, previous_tick, role, approvals):
    action = {
        "walk": "move",
        "visit": "move",
        "talk": "talk",
        "partner": "talk",
        "wording": "talk",
        "resume": "talk",
        "invite": "talk",
        "report": "talk",
        "rest": "rest",
        "start_activity": "start_activity",
    }[category]
    kind = {"talk": "speech", "start_activity": "activity_started"}.get(action, action)
    require(kind == event["event_type"], "Wrong event for model choice")
    request = approvals.pop((previous_tick, role, action), None)
    require(request is not None, f"No accepted decision for public event {event['id']}")
    return request


class CafeHours:
    """Measure what was observable during the last extended hour, independently of votes."""

    def __init__(self, initial):
        self.previous = initial["businesses"][0]
        self.base = self.previous["closing_hour"]
        self.windows = defaultdict(Counter)
        self.model_motions = set()
        self.model_votes = set()

    def observe(self, frame, now):
        town = frame["town_society"]
        shop = town["businesses"][0]
        previous, self.previous = self.previous, shop
        if len(town["issues"]) > 1:
            review = town["issues"][-1]
            for e in frame["recent_events"]:
                if e["tick_no"] != frame["tick"] or e["event_type"] != "town_issue":
                    continue
                p = e["payload"]
                if p["source"] != "llm" or p["issue_id"] != review["id"]:
                    continue
                if p["action"] == "propose":
                    self.model_motions.add(review["id"])
                elif p["action"] == "ballot":
                    self.model_votes.add((review["id"], e["actor_agent_id"]))
        close = shop["closing_hour"]
        if close <= self.base or now.hour != close - 1 or previous["closing_hour"] != close:
            return
        window = self.windows[now.date(), close]
        window["slots"] += 1
        window["sold"] += shop["served"] - previous["served"]
        window["empty"] += previous["stock"] == 0
        staff = {
            c["to_id"]
            for c in town["contracts"]
            if c["kind"] == "employment" and c["from_id"] == shop["id"] and c["status"] == "active"
        }
        actions = {
            e["event_type"]
            for e in frame["recent_events"]
            if e["tick_no"] == frame["tick"]
            and e["location_id"] == shop["location_id"]
            and e["actor_agent_id"] in staff
        }
        window["staffed"] += "work" in actions
        window["listening"] += "work" not in actions and "listen" in actions
        window["present"] += any(
            a["id"] not in staff
            and a["current_location_id"] == shop["location_id"]
            and not a["movement"]
            for a in frame["agents"]
        )

    def summary(self, town):
        windows = [w for w in self.windows.values() if w["slots"] == 12]
        issues = town["issues"]
        reviews = issues[1:]
        return dict(
            extended=int(bool(issues) and issues[0]["status"] == "passed"),
            late_windows=len(windows),
            late_staffed_slots=sum(w["staffed"] for w in windows),
            late_listening_slots=sum(w["listening"] for w in windows),
            late_full_shifts=sum(w["staffed"] == 12 for w in windows),
            late_unstaffed=sum(not w["staffed"] for w in windows),
            late_no_visitors=sum(not w["present"] for w in windows),
            late_stockout=sum(w["empty"] > 0 for w in windows),
            late_sales=sum(w["sold"] for w in windows),
            reviews=len(reviews),
            shortened=sum(i["status"] == "passed" for i in reviews),
            reviews_rejected=sum(i["status"] == "rejected" for i in reviews),
            model_motions=len(self.model_motions),
            model_review_votes=len(self.model_votes),
            closing_hour=town["businesses"][0]["closing_hour"],
        )


def public_counts(folder, result, homes, approvals=None, writer=None):
    frames = sorted(folder.glob("[0-9]*.json"))
    first = json.loads(frames[0].read_bytes())
    run = first["run"]["id"]
    start = datetime.fromisoformat(first["world_time"])
    roles = {a["id"]: a["config_id"] for a in first["agents"]}
    units_enabled = any(a.get("room_id") for a in first["agents"])
    require(first["tick"] == 0 and start.hour == 6 and not start.minute, "Changed starting time")
    workers = {"alice": "cafe", "truman": "office", "friend": "office", "spouse": "hospital"}
    for a in first["agents"]:
        if a["occupation"] in ("咖啡店员", "港务职员"):
            workers[a["config_id"]] = "cafe" if a["occupation"] == "咖啡店员" else "office"
    require(
        len(workers) == 17 and len(set(roles.values())) == 30,
        f"Changed population in {folder.name}",
    )
    previous = start
    previous_tick = None
    matches = dict(result.get("public_matches", {}))
    linked, quotes = Counter(), Counter()
    total = Counter()
    digest = sha256()
    contacts = Contacts()
    cafe = CafeHours(first["town_society"])
    dialogs = defaultdict(list)
    outside = set()
    outings = {}
    worked = set()
    workers_at = Counter()
    last_opening = {}
    seen = set()
    opening = {shop["id"]: shop["balance"] for shop in first["town_society"]["businesses"]}
    for file in frames:
        raw = file.read_bytes()
        digest.update(raw)
        frame = json.loads(raw)
        now = datetime.fromisoformat(frame["world_time"])
        tick = frame["tick"]
        actors = {a["id"]: a for a in frame["agents"]}
        require(
            int(file.stem) == tick and now == start + timedelta(minutes=tick * 5),
            f"Clock mismatch at {file}",
        )
        require(
            not tick or next_frame(previous, now),
            f"Missing frames before {file}",
        )
        society = frame["town_society"]
        require(
            frame["run"]["id"] == run
            and {k: a["config_id"] for k, a in actors.items()} == roles
            and len(society["residents"]) == 30,
            f"Roster mismatch at {file}",
        )
        if units_enabled:
            for key, actor_state in actors.items():
                unit = homes.get(roles[key])
                location = actor_state["current_location_id"]
                expected = None
                if (
                    unit
                    and location == run + "-" + unit.split("/")[0]
                    and not actor_state["movement"]
                ):
                    expected = run + "-" + unit
                require(actor_state.get("room_id") == expected, f"Wrong unit at {file}")
        contacts.observe(frame)
        cafe.observe(frame, now)
        for shop in society["businesses"]:
            require(
                shop["balance"]
                == opening[shop["id"]] + shop["sales"] - shop["costs"] - shop["wages"],
                f"Imbalance at {file}",
            )
            total["business_arrears"] = max(total["business_arrears"], shop["arrears"])
        total["resident_arrears"] = max(
            total["resident_arrears"], max(r["arrears"] for r in society["residents"])
        )
        for event in frame["recent_events"]:
            kind = event["event_type"]
            if matches and event["tick_no"] == tick and event["id"] in matches:
                category, verbatim = matches.pop(event["id"])
                linked[category] += 1
                quotes[category] += int(verbatim)
                if writer is not None:
                    request = link_decision(
                        category, event, previous_tick, roles[event["actor_agent_id"]], approvals
                    )
                    writer.writerow(
                        [
                            folder.parents[1].name,
                            request,
                            tick,
                            str(UUID(event["id"])),
                            category,
                            int(verbatim),
                        ]
                    )
            if kind not in ("speech", "work"):
                continue
            actor, peer = event["actor_agent_id"], event["target_agent_id"]
            location = event["location_id"]
            site = (location or "").removeprefix(run + "-")
            payload = event["payload"]
            # Confirmation can add an outing link to the original invitation one frame later.
            if payload.get("outing_id"):
                if kind == "speech" and payload.get("message") in (REUNION, CAFE_MEETING):
                    if event["tick_no"] == tick:
                        event["onsite"] = all(
                            actors[key]["current_location_id"] == location for key in (actor, peer)
                        )
                        outings[event["id"]] = event
                else:
                    outings[event["id"]] = event
            if event["id"] in seen:
                continue
            seen.add(event["id"])
            require(event["tick_no"] == tick, f"Late event at {file}")
            day = (tick - 1) // 288
            if kind == "work":
                total["work"] += 1
                valid = (
                    workers.get(roles[actor]) == site
                    and actors[actor]["current_location_id"] == location
                )
                if valid:
                    worked.add((actor, day))
                    workers_at[roles[actor]] += 1
                else:
                    total["work_mismatch"] += 1
                continue
            total["speech"] += 1
            message = payload["message"]
            chat_id = payload.get("conversation_id")
            if not chat_id:
                total["unthreaded"] += 1
                chat_id = ("speech", event["id"])
            turns = dialogs[chat_id]
            if not turns and peer and location:
                if site not in ("apartment", "bachelor-apt"):
                    outside.add(chat_id)
                key = (actor, peer, location)
                if key in last_opening:
                    total["opportunities"] += 1
                    repeated = message == last_opening[key]
                    total["repeats"] += repeated
                    if chat_id in outside:
                        total["outside_opportunities"] += 1
                        total["outside_repeats"] += repeated
                last_opening[key] = message
            turns.append(((now.date() - start.date()).days, actor, peer, message))
            if (
                site in ("apartment", "bachelor-apt")
                and peer
                and all(
                    actors[key]["current_location_id"] == location and not actors[key]["movement"]
                    for key in (actor, peer)
                )
            ):
                total["home_speech"] += 1
                units = [homes.get(roles[k], "") for k in (actor, peer)]
                total["cross_room"] += (
                    len({u if u.startswith(site + "/") else "" for u in units}) > 1
                )
        previous, previous_tick = now, tick
    require(not matches, f"Missing public action in {folder}")
    for category, detail in result.get("receipts", {}).items():
        require(
            linked[category] == detail.get("observed", 0)
            and quotes[category] == detail.get("verbatim", 0),
            f"Unmatched {category} receipt in {folder}",
        )
    for chat, turns in dialogs.items():
        if len({r[1] for r in turns}) > 1:
            total["two_way"] += 1
            if len(turns) >= 3:
                kind = long_chat_kind(turns)
                total["three_plus"] += 1
                total[kind] += 1
                if chat in outside:
                    total["outside_three_plus"] += 1
                    total["outside_" + kind] += 1
    require(total["unthreaded"] == result.get("unthreaded", 0), "Unthreaded speech mismatch")
    verify = result["dialogue"]
    require(
        (total["three_plus"], total["two_way"], total["repeats"], total["opportunities"])
        == (
            verify["three_plus"],
            verify["two_way"],
            verify["repeat_starts"],
            verify["repeat_opportunities"],
        ),
        f"Dialogue mismatch at {folder}",
    )
    require(
        len(frames) == result["frames"] and tick == result["tick"],
        f"Frame count mismatch at {folder}",
    )
    return dict(
        frames=len(frames),
        frames_sha256=digest.hexdigest(),
        conversations=len(dialogs),
        outside_conversations=len(outside),
        unique_lines=len({turn[3] for turns in dialogs.values() for turn in turns}),
        sales=sum(shop["sales"] for shop in society["businesses"]),
        wages=sum(shop["wages"] for shop in society["businesses"]),
        **{
            k: total[k]
            for k in (
                "speech",
                "unthreaded",
                "home_speech",
                "cross_room",
                "opportunities",
                "repeats",
                "two_way",
                "three_plus",
                "outside_opportunities",
                "outside_repeats",
                "outside_three_plus",
                "work",
                "work_mismatch",
                "business_arrears",
                "resident_arrears",
            )
        },
        worker_days=sum(day < tick // 288 for _, day in worked),
        worker_days_possible=len(workers) * (tick // 288),
        **{f"work_{actor}": workers_at[actor] for actor in ("alice", "truman", "friend", "spouse")},
        **outing_counts(outings.values(), start, now),
        **topic_counts(dialogs),
        **{prefix + k: total[prefix + k] for prefix in ("", "outside_") for k in LONG_CHATS},
        **contacts.summary(),
        **contacts.summary("outside_"),
        **contacts.interruptions(),
        **contacts.interruptions("outside_"),
        **contacts.continuity(
            now.date(), {k for k, v in roles.items() if v.startswith("resident-")}
        ),
        **cafe.summary(society),
    )


def decisions(result):
    totals = {f"action_{key}": value for key, value in result["action_outcomes"].items()}
    for category, detail in result.get("receipts", {}).items():
        require(
            detail["chosen"]
            == sum(detail.get(k, 0) for k in ("observed", "listening", "encounter", "other"))
            and detail.get("verbatim", 0) <= detail.get("observed", 0)
            and detail.get("two_way_within_hour", 0)
            <= detail.get("met_within_hour", 0)
            <= detail.get("completed", 0),
            f"Inconsistent {category} evidence",
        )
        for key, count in detail.items():
            totals[f"{category}_{key}"] = count
        if category in ("walk", "visit", "start_activity"):
            totals[f"{category}_pending"] = (
                detail.get("observed", 0)
                - detail.get("completed", 0)
                - detail.get("activity_interrupted", 0)
            )
            require(totals[f"{category}_pending"] >= 0, f"Duplicate completion for {category}")
    totals.update({f"offered_{k}": n for k, n in result.get("offers", {}).items()})
    changes = result["usage"].get("changes", {})
    if "receipts" in result:
        require(
            {kind: row["chosen"] for kind, row in result["receipts"].items()} == changes,
            "Decisions differ from action receipts",
        )
    changed = sum(
        n
        for conversion, n in result["usage"].get("overrides", {}).items()
        if len(set(conversion.split("->"))) == 2
    )
    require(changed == sum(result["action_outcomes"].values()), "Unaccounted action change")
    totals["action_changed"] = changed
    return totals


def comparisons(records, seeds=SEEDS):
    scores = {(r["arm"], r["seed"]): r for r in records if r["included"]}

    def compare(left, right, metrics):
        pairs = [(n, scores.get((left, n)), scores.get((right, n))) for n in seeds]
        return {
            key + ("/" + denom if denom else ""): paired(pairs, key, denom)
            for key, denom in metrics
        }

    social = [
        ("repeats", "opportunities"),
        ("three_plus", None),
        ("two_way", None),
        ("three_plus", "conversations"),
        ("contacts", None),
        ("opened", "contacts"),
        ("answered", "opened"),
        ("third_turn", "answered"),
        ("outside_contacts", None),
        ("outside_opened", "outside_contacts"),
        ("outside_answered", "outside_opened"),
        ("outside_third_turn", "outside_answered"),
        ("outside_left_before_reply", "outside_opened"),
        ("outside_left_before_third", "outside_answered"),
        ("outside_reopened", "outside_opened"),
        ("reunited", "topic_pairs"),
        ("revisited", "reunited"),
        ("topic_completed", "revisited"),
        ("keyword_revisited", "reunited"),
        ("keyword_replies", "keyword_revisited"),
        ("keyword_third", "keyword_replies"),
        ("outside_repeats", "outside_opportunities"),
        ("outside_three_plus", None),
        *((prefix + k, None) for prefix in ("", "outside_") for k in LONG_CHATS),
        ("continued", None),
        ("replied", None),
        ("worker_days", "worker_days_possible"),
        ("met", "due"),
    ]
    result = {
        "after_minus_offline": compare("offline", "after", social),
        "after_minus_blind": compare(
            "blind",
            "after",
            [
                ("scheduled", "plans"),
                ("observed", "plans"),
                ("observed", "scheduled"),
                ("focus_wander_observed", "focus_wander_plans"),
                ("focus_socialize_observed", "focus_socialize_plans"),
                ("focus_rest_observed", "focus_rest_plans"),
            ],
        ),
    }
    if seeds == SEEDS:
        result["after_minus_before"] = compare(
            "before",
            "after",
            social
            + [("action_changed", "reactor_accepted"), ("action_observed", "reactor_accepted")],
        )
    return result


def trial_metrics(path, model_usage, homes, approvals=None, writer=None):
    arm, sep, suffix = path.name.rpartition("-")
    expected = ARMS.get(arm) if sep and suffix.isdecimal() else None
    row = dict(
        trial=path.name,
        arm=arm or path.name,
        seed=int(suffix) if expected else None,
        sample="separate",
        included=False,
        **model_usage,
    )
    summaries = list((path / "isolated").glob("*.json"))
    if not summaries:
        # Old runs could fail in summarization after closing the ledger. Recover only public facts.
        folder = path / "isolated" / f"{expected}-1440-seed{row['seed']}"
        if expected and (folder / "1440.json").is_file():
            public = summarize(folder)
            require(public["tick"] == 1440, f"Invalid final tick in {path.name}")
            row.update(ticks=1440, sample="frames_only", **public_counts(folder, public, homes))
        return row
    require(len(summaries) == 1, f"Multiple results in {path.name}")
    result = json.loads(summaries[0].read_bytes())
    mode = result["mode"]
    seed = result["seed"]
    usage = result["usage"]
    require(
        model_usage["calls"] == usage["requests"]
        and model_usage["accepted"] == usage.get("accepted", 0),
        f"Usage mismatch at {path.name}",
    )
    require(
        mode == "offline" if not row["calls"] else mode != "offline",
        f"Missing paid requests in {path.name}",
    )
    if expected:
        require(mode == expected and seed == row["seed"], f"Wrong arm or seed in {path.name}")
        if arm != "before":
            require(
                result["focus_hint"] == (arm not in ("blind", "offline")),
                f"Unexpected focus condition in {path.name}",
            )
    sample = "separate"
    if arm == "full":
        if seed in FULL:
            sample = "stress"
    elif expected and seed in SEEDS:
        sample = "primary"
    elif arm in ("after", "blind", "offline") and seed in REPLICATION:
        sample = "replication"
    row.update(
        seed=seed,
        sample=sample,
        mode=mode,
        ticks=result["tick"],
        seconds=result["elapsed_s"],
        included=sample != "separate" and result["tick"] == 1440 and not row["skipped"],
        summary_sha256=sha256(summaries[0].read_bytes()).hexdigest(),
    )
    row.update(decisions(result))
    if row["ticks"] != 1440 or (sample == "separate" and arm != "offline"):
        return row
    row.update(focus(result))
    require(
        0 <= row["observed"] <= row["scheduled"] <= row["plans"] <= row["valid_nights"] <= 24,
        f"Broken focus linkage in {path.name}",
    )
    row["hints_used"] = usage.get("prior_reflections_used", 0)
    if mode != "offline":
        require(
            row["reactor_accepted"] == usage.get("topics", {}).get("reactor", 0)
            and row["scheduled"] == usage["prior_focus_scheduled"]
            and row["hints_used"] == (0 if arm == "blind" else row["plans"]),
            f"Schedule mismatch in {path.name}",
        )
    folder = summaries[0].with_suffix("")
    if arm != "before":
        require(
            household_roster(json.loads((folder / "0000.json").read_bytes())) == homes,
            f"Changed units in {path.name}",
        )
    row.update(public_counts(folder, result, homes, approvals, writer))
    return row


def read_pool(root):
    path = root / "budget.sqlite"
    if not path.exists():
        require(not any(root.glob("*/budget.jsonl")), "Missing shared budget")
        return 0, 0, {}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        ceiling, used = db.execute("SELECT ceiling,used FROM budget WHERE id=1").fetchone()
        entries = {k: (h, p) for k, h, p in db.execute("SELECT id,held,peak FROM requests")}
    require(
        used == sum(h if p is None else p for h, p in entries.values()) <= ceiling,
        "Study budget does not reconcile",
    )
    return ceiling, used, entries


def audit(root, *, partial=False):
    dirs = sorted(
        d
        for d in root.iterdir()
        if d.is_dir()
        and any(
            (d / field).exists()
            for field in ("isolated", "budget.jsonl", "active.lock", "worker.json")
        )
    )
    locked = [d for d in dirs if (d / "active.lock").exists() or (d / "worker.json").exists()]
    require(partial or not locked, "Study still running or interrupted. Use AI_PARTIAL=1")
    require(dirs, "No trials to report")
    ref = next(
        (
            frame
            for d in dirs
            if d not in locked and d.name.partition("-")[0] in {"after", "offline", "blind", "full"}
            for frame in (d / "isolated").glob("*/0000.json")
        ),
        None,
    )
    homes = household_roster(json.loads(ref.read_bytes())) if ref else {}
    ceiling, used, entries = read_pool(root)
    if partial:
        root = root / "partial"
        root.mkdir(exist_ok=True)
    hashes = set()
    tables = []
    with (
        (root / "requests.csv.tmp").open("w", encoding="utf8", newline="") as stream,
        (root / "actions.csv.tmp").open("w", encoding="utf8", newline="") as actions,
    ):
        links = csv.writer(actions)
        links.writerow(["trial", "request", "event_tick", "event_id", "kind", "verbatim"])
        writer = csv.writer(stream)
        writer.writerow(
            [
                "trial",
                "request",
                "utc",
                "tick",
                "topic",
                "status",
                "accepted",
                "response_hash",
                "input",
                "cached",
                "written",
                "output",
                "latency_ms",
                "estimate_nusd",
                "bound_nusd",
            ]
        )
        for directory in dirs:
            if directory in locked:
                continue
            approvals = {}
            usage = ledger(directory, entries, hashes, writer, approvals)
            table = trial_metrics(directory, usage, homes, approvals, links)
            tables.append(table)
            print(
                directory.name,
                table["calls"],
                "included" if table["included"] else "separate",
                flush=True,
            )
    require(not entries or (partial and locked), "Unexplained study charges")
    omitted = sum(h if p is None else p for h, p in entries.values())
    included = [(r["arm"], r["seed"]) for r in tables if r["included"]]
    require(len(included) == len(set(included)), "Repeated world within the same condition")
    require(
        sum(t["peak"] + t["retained"] for t in tables) + omitted == used, "Ledger differs from pool"
    )
    (root / "requests.csv.tmp").replace(root / "requests.csv")
    (root / "actions.csv.tmp").replace(root / "actions.csv")
    fields = dict.fromkeys(k for t in tables for k in t)
    with (root / "seeds.csv").open("w", encoding="utf8", newline="") as stream:
        sheet = csv.DictWriter(stream, fieldnames=list(fields))
        sheet.writeheader()
        for row in tables:
            default = (
                0
                if row.get("summary_sha256") and row.get("frames") and row["arm"] != "before"
                else ""
            )
            sheet.writerow({k: row.get(k, default) for k in fields})
    summary = dict(
        partial=partial,
        excluded_locked=[d.name for d in locked],
        unmatched_requests=len(entries),
        unmatched_usd=omitted / COST_SCALE,
        model=MODEL if ceiling else "offline",
        budget_usd=ceiling / COST_SCALE,
        bound_usd=used / COST_SCALE,
        estimate_usd=sum(t["estimate"] for t in tables) / COST_SCALE,
        unmetered_reserve_usd=sum(t["retained"] for t in tables) / COST_SCALE,
        unique_ids=len(hashes),
        **{
            k: sum(r[k] for r in tables)
            for k in (
                "calls",
                "accepted",
                "metered",
                "transport",
                "rejected",
                "unknown",
                "cooldowns",
                "skipped",
                "input",
                "cached",
                "written",
                "output",
                "digests",
                "duplicates",
            )
        },
        included={
            sample: dict(
                Counter(r["arm"] for r in tables if r["included"] and r["sample"] == sample)
            )
            for sample in ("primary", "stress", "replication")
        },
        separate=[r["trial"] for r in tables if not r["included"]],
        comparisons=comparisons(tables),
        replication=comparisons(tables, REPLICATION),
    )
    if any(r["skipped"] and r.get("frames") and r["sample"] == "primary" for r in tables):
        all_worlds = [
            dict(r, included=True) for r in tables if r.get("frames") and r["sample"] == "primary"
        ]
        summary["including_fallback"] = comparisons(all_worlds)
    temp = root / "report.json.tmp"
    temp.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf8")
    temp.replace(root / "report.json")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", required=True)
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    root = trial_dir(Path(__file__).resolve().parents[2], "study", args.study).parent
    require(bool(args.study), "AI_STUDY required")
    result = audit(root, partial=args.partial)
    print(
        json.dumps(
            {
                k: v
                for k, v in result.items()
                if k not in {"comparisons", "replication", "including_fallback"}
            }
        )
    )
