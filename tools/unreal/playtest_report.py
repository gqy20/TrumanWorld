"""Offline INT-023 review. Never feed review evidence back into player decisions."""

import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from urllib.parse import quote

GOALS = {
    "newcomer": "你第一次来到这里。进入小镇，弄懂这里有什么、自己能做什么。",
    "social": "和小镇里的一名居民交谈，得到对方的回应。",
    "director": "作为导演，在小镇制造一次意外，观察它带来的影响。",
}


def _rows(folder, name, warnings):
    path = folder / f"{name}.jsonl"
    if not path.is_file():
        warnings.append(f"缺少 {path.name}")
        return
    with path.open(encoding="utf-8-sig", errors="replace") as f:
        for i, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError()
            except ValueError:
                warnings.append(f"{path.name} 第 {i} 行无效")
                continue
            yield row


def _number(n):
    return type(n) in (int, float) and 0 <= n < math.inf


def _verify(profile, events, discoveries):
    view = {}
    talk = None
    receipts = {}
    frames = set()
    outage = None
    sky = None
    entered = False
    clue = "未发现相应操作"
    for e in events:
        kind = e.get("event")
        code = e.get("code")
        tick = e.get("tick")
        action = e.get("action")
        ok = e.get("http_status") in (200, 201, 202, 204)
        if profile == "newcomer":
            if code == "TW_LIVE_APPLIED" or kind == "live.acknowledged":
                entered = True
            if kind == "play.view":
                view = e
            continue
        if profile == "social":
            if kind == "play.switch" or (kind == "play.action" and action != "talk"):
                talk = None
                view = {}
            if kind == "play.action" and action == "talk":
                talk = None
                if not ok:
                    clue = "交谈请求未被接受"
                elif (
                    view.get("role") in ("resident", "truman")
                    and e.get("role", view["role"]) == view["role"]
                ):
                    talk = dict(view, request_id=e.get("request_id"))
                    clue = "交谈已受理，未核实新增回复"
                else:
                    clue = "交谈前缺少同一角色的视图"
            if kind == "play.view":
                if talk and e.get("role") != talk["role"]:
                    talk = None
                if (
                    talk
                    and _number(tick)
                    and _number(talk.get("tick"))
                    and tick > talk["tick"]
                ):
                    if (
                        talk.get("request_id")
                        and e.get("reply_to") == talk["request_id"]
                    ):
                        return True, f"交谈已受理，第 {tick} 步已核对同一请求的回复"
                    if (
                        not talk.get("request_id")
                        and e.get("replied") is True
                        and _number(e.get("turns"))
                        and _number(talk.get("turns"))
                        and e["turns"] > talk["turns"]
                    ):
                        return (
                            True,
                            f"交谈已受理，第 {tick} 步有回复，记录 {talk['turns']} → {e['turns']} 条",
                        )
                    if not talk.get("request_id"):
                        talk = None
                view = e
            continue
        if profile != "director":
            continue
        key = e.get("request_id")
        if not isinstance(key, str):
            key = None
        if kind == "director.receipt" and e.get("event_type") in (
            "power_outage",
            "shutdown",
        ):
            if e.get("status") == "accepted" and key and e.get("location_id"):
                receipts[key] = e
                clue = "干预已受理，未核实现场变化"
        elif kind == "director.observed" and key and key in receipts:
            prior = receipts[key]
            if (
                e.get("location_id") == prior["location_id"]
                and e.get("event_type", prior["event_type"]) == prior["event_type"]
                and isinstance(e.get("frame_id"), str)
                and e["frame_id"]
            ):
                frames.add(e["frame_id"])
                clue = "宿主观察到同地点变化，缺少客户端应用回执"
        elif (
            kind == "live.acknowledged" or code == "TW_LIVE_APPLIED"
        ) and key in frames:
            return True, "干预已受理，同地点变化已由客户端确认"
        elif kind == "play.view":
            if sky and e.get("sky") == sky:
                return True, "天气干预后，世界视图显示了目标天气"
            view = e
        elif (
            kind in ("play.action", "play.environment")
            and ok
            and e.get("role") == "director"
        ):
            if action in ("shutdown", "power_outage"):
                clue = "干预已受理，未核实现场变化"
                if action == "power_outage" and not key and _number(view.get("tick")):
                    outage = view["tick"]
            elif (
                action in ("cloudy", "rain", "clear")
                and view.get("sky")
                and view["sky"] != action
            ):
                sky = action
                clue = "天气请求已受理，未核实变化"
        elif outage is not None and _number(tick) and outage < tick <= outage + 3:
            message = str(e.get("message", ""))
            if (
                code == "TW_TOWN_POWER"
                and (
                    e.get("outages")
                    or re.search(r"TW_TOWN_POWER tick=\d+ outages=\S+", message)
                )
            ) or (
                code == "TW_CAFE_POWER"
                and (
                    e.get("outage") in (1, "1")
                    or "TW_CAFE_POWER tick=" + str(tick) + " outage=1" in message
                )
            ):
                return (
                    True,
                    f"断电请求后第 {tick} 步出现停电画面标记，地点因果未单独核实",
                )
    if profile == "newcomer":
        if not entered or not view:
            return False, "缺少小镇视图或客户端入场回执"
        if discoveries:
            return True, "已入场并记录发现。理解程度需结合画面人工判断"
        return False, "已入场，未记录发现"
    return False, clue


def _clean(value):
    return (
        " ".join(str(value).split())
        .replace("|", "｜")
        .replace("<", "＜")
        .replace("[", "［")[:180]
    )


def _review(folder):
    warnings = []
    try:
        meta = json.loads((folder / "manifest.json").read_text(encoding="utf-8-sig"))
        if not isinstance(meta, dict):
            raise ValueError()
    except (ValueError, FileNotFoundError):
        meta = {}
        warnings.append("缺少或无法读取 manifest.json")
    profile = _clean(meta.get("profile", "unknown"))
    actions = list(_rows(folder, "actions", warnings))
    observations = list(_rows(folder, "observations", warnings))
    failures = Counter()

    def events():
        for e in _rows(folder, "events", warnings):
            kind = e.get("event")
            if kind in (
                "play.rejected",
                "play.control_failed",
                "live.fetch_failed",
                "live.rejected",
            ):
                failures[kind] += 1
            elif (
                kind in ("play.action", "play.environment", "play.walk")
                and _number(e.get("http_status"))
                and e["http_status"] >= 400
            ):
                failures["请求被拒"] += 1
            elif kind == "director.receipt" and e.get("status") == "rejected":
                failures["导演指令被拒"] += 1
            yield e

    stream = events()
    discoveries = [o for o in observations if o.get("type") == "discovery"]
    verified, evidence = _verify(profile, stream, discoveries)
    for _ in stream:
        pass
    issues = [o for o in observations if o.get("type") in ("confusion", "blocked")]
    if len(observations) >= 15 and all(
        o.get("type") != "discovery" for o in observations[-15:]
    ):
        issues.append(dict(observations[-1], text="连续 15 步没有记录新发现"))
    shots = {
        a["step"]: a["screenshot"]
        for a in actions
        if _number(a.get("step"))
        and re.fullmatch(
            r"screenshots/[0-9]+\.(?:jpg|png)", str(a.get("screenshot", ""))
        )
        and (folder / a["screenshot"]).is_file()
    }
    status = meta.get("status", "unknown")
    outcome = meta.get("outcome", "unknown")
    success = verified and status == "completed" and outcome == "success"
    duration = meta.get("duration")
    duration = duration if _number(duration) else None
    return dict(
        run=_clean(meta.get("run", folder.name)),
        profile=profile,
        version=_clean(meta.get("version", "未知")),
        status=_clean(status),
        outcome=_clean(outcome),
        success=success,
        evidence=evidence,
        verified=verified,
        shots=shots,
        observations=observations,
        steps=len(actions),
        duration=duration,
        issues=issues,
        discoveries=discoveries,
        failures=failures,
        warnings=warnings,
        scripted=bool(meta.get("showcase") or meta.get("mode") == "showcase"),
    )


def report(folder: Path):
    data = _review(folder)
    result = "核实完成" if data["success"] else "未核实完成"
    duration = data["duration"]
    lines = [
        f"# 试玩复盘 · {data['run']}",
        "",
        GOALS.get(data["profile"], "未知任务"),
        "",
        f"版本 {data['version']} · {data['steps']} 步 · "
        + (f"{duration:.1f} 秒" if duration is not None else "时长未知"),
        "",
        f"玩家自报 {data['outcome']} · 录制状态 {data['status']} · **{result}**",
        "",
        data["evidence"],
        "",
        "## 卡点和失败",
        "",
    ]
    for row in data["issues"]:
        stamp = row.get("time")
        at = f"{stamp:.1f} 秒" if _number(stamp) else "时间未知"
        step = row.get("step")
        shot = data["shots"].get(step) if _number(step) else None
        link = f" [画面]({shot})" if shot else ""
        lines.append(
            f"- 第 {_clean(step)} 步 · {at} · {_clean(row.get('text', ''))}{link}"
        )
    lines.extend(f"- {key} × {count}" for key, count in data["failures"].items())
    if data["outcome"] == "timeout":
        lines.append("- 实录时间耗尽，未完成目标。")
    elif data["outcome"] == "blocked" and not data["issues"]:
        lines.append("- 玩家报告受阻，缺少具体观察记录。")
    elif not data["issues"] and not data["failures"]:
        lines.append("未记录明确卡点。")
    if data["discoveries"]:
        lines += ["", "## 玩家发现", ""] + [
            "- " + _clean(o.get("text", "")) for o in data["discoveries"]
        ]
    if data["warnings"]:
        lines += ["", "## 证据缺口", ""] + ["- " + w for w in data["warnings"][:10]]
    if data["observations"]:
        lines += ["", "## 解说与操作后画面", ""]
        for row in data["observations"]:
            step, at = row.get("step"), row.get("time")
            if not _number(step) or not _number(at):
                continue
            shot = data["shots"].get(step)
            label = f"{int(at) // 60:02}:{int(at) % 60:02}"
            if (folder / "commentary.mp4").is_file():
                label = f"[{label}](commentary.mp4#t={at:.2f})"
            link = f" · [截图]({shot})" if shot else ""
            lines.append(f"- {label} · {_clean(row.get('text', ''))}{link}")
    for clip in sorted((folder / "clips").glob("key-[0-9][0-9].mp4")):
        lines.append(f"- [原速片段 {clip.stem[-2:]}](clips/{clip.name})")
    for filename in (
        "gameplay.mp4",
        "commentary.mp4",
        "subtitles.srt",
        "timeline.json",
    ):
        if (folder / filename).is_file():
            lines += ["", f"[{filename}]({filename})"]
    path = folder / "report.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf8")
    return path


def summary(folders: list[Path], output: Path):
    groups = defaultdict(list)
    links = []
    for folder in dict.fromkeys(f.resolve() for f in folders):
        row = _review(folder)
        if row["profile"] not in GOALS or row["scripted"]:
            continue
        groups[row["profile"], row["version"]].append(row)
        path = folder / "report.md"
        name = row["run"]
        if path.is_file() and path.drive == output.resolve().drive:
            name = f"[{name}]({quote(path.relative_to(output.resolve().parent, walk_up=True).as_posix())})"
        links.append(
            f"- {name} · {row['profile']} · {row['version']} · {row['outcome']} · {row['evidence']}"
        )
    lines = [
        "# 盲玩版本对比",
        "",
        "按任务分组。完成须录制结束、玩家自报成功且日志支持。中断和超时计入分母，固定路线不计。耗时取已完成局中位数。",
        "",
        "|任务|版本|核实完成|完成率|自报成功未核实|超时|中断|有卡点局|耗时（秒）|",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for (profile, version), rows in sorted(groups.items()):
        count = len(rows)
        wins = sum(r["success"] for r in rows)
        times = [
            r["duration"] for r in rows if r["success"] and r["duration"] is not None
        ]
        fields = [
            profile,
            version,
            f"{wins}/{count}",
            f"{wins / count:.1%}",
            sum(r["outcome"] == "success" and not r["success"] for r in rows),
            sum(r["outcome"] == "timeout" for r in rows),
            sum(r["status"] == "interrupted" for r in rows),
            sum(
                bool(r["issues"] or r["failures"] or r["outcome"] == "blocked")
                for r in rows
            ),
            f"{median(times):.1f}" if times else "—",
        ]
        lines.append("|" + "|".join(map(str, fields)) + "|")
    lines += ["", "## 单局核对", "", *(links or ["没有可比较的盲玩记录。"])]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf8")
    return output
