"""Independently check exported comparisons, event links, source digests and costs."""

import argparse
import csv
from hashlib import sha256
import json
import math
import random
import statistics
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from scripts.town_study import LONG_CHATS, SEEDS, REPLICATION, read_pool
from scripts.town_trial import trial_dir


def check(ok, message):
    if not ok:
        raise ValueError(message)


def rows(folder, name):
    with (folder / name).open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def count(row, key):
    return int(row.get(key) or 0)


def paired(group, seeds, table):
    lines = []
    for name, stats in group.items():
        right, left = name.split("_minus_")
        heading = f"{left} -> {right}"
        for metric, summary in stats.items():
            num, _, den = metric.partition("/")
            values, omitted, baseline, treatment = [], [], [], []
            for seed in seeds:
                a = table.get(f"{left}-{seed}")
                b = table.get(f"{right}-{seed}")
                if not a or not b or (den and (not count(a, den) or not count(b, den))):
                    omitted.append(seed)
                    continue
                if den:
                    baseline.append(100 * count(a, num) / count(a, den))
                    treatment.append(100 * count(b, num) / count(b, den))
                else:
                    baseline.append(count(a, num))
                    treatment.append(count(b, num))
                values.append(treatment[-1] - baseline[-1])
            n = len(values)
            check(n == summary["n"] and omitted == summary["omitted"], metric)
            if not n:
                continue
            up = sum(v > 0 for v in values)
            down = sum(v < 0 for v in values)
            size = up + down
            p = min(
                1,
                sum(math.comb(size, j) for j in range(min(up, down) + 1)) * 2 / 2**size,
            )
            check(
                [up, down, n - size, round(p, 6)]
                == [summary[k] for k in ("higher", "lower", "ties", "sign_p")],
                metric,
            )
            check(round(statistics.mean(values), 4) == summary["mean"], metric)
            rng = random.Random(42)
            draws = sorted(sum(rng.choices(values, k=n)) / n for _ in range(20000))
            check(summary["ci95"] == [round(draws[j], 4) for j in (500, 19499)], metric)
            if heading:
                lines.append(heading)
                heading = None
            unit = "%" if den else ""
            lines.append(
                f"  {metric:<36} n={n:2}  {statistics.mean(baseline):7.2f}{unit}"
                f" -> {statistics.mean(treatment):7.2f}{unit}"
                f"  ({summary['mean']:+.2f}{' pp' if den else ''})"
            )
    return lines


def check_continuity(row):
    def series(*keys):
        values = [int(row[k]) for k in keys]
        check(values == sorted(values, reverse=True) and values[-1] >= 0, (row["trial"], keys))
        return values

    pairs = series("topic_pairs", "reunited", "revisited", "topic_answers", "topic_completed")
    keywords = ""
    if "keyword_revisited" in row:
        loose = series("reunited", "keyword_revisited", "keyword_replies", "keyword_third")
        check(all(a >= b for a, b in zip(loose, pairs[1:], strict=True)), row["trial"])
        keywords = f"  关键词续谈/接话/第三句 {'/'.join(map(str, loose[1:]))}"
    regular = series("ordinary_pairs", "ordinary_reunited", "ordinary_revisited")
    check(all(a >= b for a, b in zip(pairs[:3], regular, strict=True)), row["trial"])
    for prefix in ("", "outside_"):
        opened, answered, third = series(
            prefix + "opened", prefix + "answered", prefix + "third_turn"
        )
        series(prefix + "opened", prefix + "reopened")
        check(0 <= int(row[prefix + "left_before_reply"]) <= opened - answered, row["trial"])
        check(0 <= int(row[prefix + "left_before_third"]) <= answered - third, row["trial"])
    for k in ("late_unstaffed", "late_no_visitors", "late_stockout"):
        series("late_windows", k)
    attendance = ""
    if "late_staffed_slots" in row:
        windows, full = series("late_windows", "late_full_shifts")
        part = windows - full - int(row["late_unstaffed"])
        slots = int(row["late_staffed_slots"])
        check(part >= 0 and part <= slots - full * 12 <= part * 11, (row["trial"], "staff"))
        attendance = f"  值班 {slots}/{12 * windows} 步  全勤 {full} 晚" if windows else ""
        if "late_listening_slots" in row:
            listening = int(row["late_listening_slots"])
            check(0 <= listening <= 12 * windows - slots, (row["trial"], "listening"))
            attendance += f"  无值班且有店员聆听 {listening} 步"
    # Older reports reused the budget reserve column for rejected motions.
    rejected = int(row["reviews_rejected"] if "reviews_rejected" in row else row["retained"])
    extended, reviews, passed, close = (
        int(row[k]) for k in ("extended", "reviews", "shortened", "closing_hour")
    )
    check(
        extended in (0, 1)
        and 0 <= reviews <= 2 * extended
        and 0 <= passed <= reviews
        and 0 <= rejected <= 1
        and passed + rejected <= reviews
        and 21 <= close <= 21 + 2 * extended - passed
        and int(row["late_sales"]) >= 0,
        (row["trial"], "cafe"),
    )
    model = ""
    if "model_motions" in row:
        motions, votes = int(row["model_motions"]), int(row["model_review_votes"])
        check(0 <= motions <= reviews and 0 <= votes <= 2 * reviews, (row["trial"], "votes"))
        model = f"  模型参与提案 {motions} 次、投票 {votes} 票"
    if row["sample"] == "separate" or keywords:
        return (
            f"{row['trial']}  昨日话题/重逢/续谈/答复/第三句 {'/'.join(map(str, pairs))}"
            f"{keywords}  普通居民前三级 {'/'.join(map(str, regular))}\n"
            f"  住宅外 开口/答复/第三句 {row['outside_opened']}/{row['outside_answered']}/"
            f"{row['outside_third_turn']}  未答/未接第三句即分开 "
            f"{row['outside_left_before_reply']}/{row['outside_left_before_third']}"
            f"  重开 {row['outside_reopened']}\n"
            f"  末小时 {row['late_windows']} 晚{attendance}  无值班 {row['late_unstaffed']}"
            f"  未见非店员 {row['late_no_visitors']} 晚  曾缺货 {row['late_stockout']} 晚\n"
            f"  末小时成交 {row['late_sales']} 笔  复议/通过/否决 {reviews}/{passed}/{rejected}"
            f"{model}  {close}:00 打烊"
        )


def model_cost(totals):
    if not totals["calls"]:
        return "离线"
    rate = "无可用估算"
    if totals["links"] and not totals["retained"]:
        rate = f"${totals['reactor_cost'] / 1e9 / totals['links']:.6f}"
    return (
        f"有效响应 {totals['accepted']}/{totals['calls']}  计量估算 ${totals['estimate'] / 1e9:.6f}"
        f"  预留 ${totals['retained'] / 1e9:.6f}  行动变更回执 {totals['links']}"
        f"  每条回执行动请求成本 {rate}"
    )


def verify(root, partial=False):
    folder = root / "partial" if partial else root
    ceiling, used, pool = read_pool(root)
    report = json.loads((folder / "report.json").read_text(encoding="utf8"))
    check(report["partial"] == partial, "report type")
    data = list(rows(folder, "seeds.csv"))
    table = {r["trial"]: r for r in data}
    details = []
    check(len(table) == len(data), "duplicate trial")
    totals = defaultdict(Counter)
    civic = defaultdict(Counter)
    digests = set()
    requests = {}
    for r in rows(folder, "requests.csv"):
        name, key = r["trial"], r["request"]
        check(name in table and key not in requests, key)
        check(int(key) in pool, "unknown request")
        held, charge = pool.pop(int(key))
        check(charge is None if not r["input"] else charge is not None, key)
        check((held if charge is None else charge) == int(r["bound_nusd"]), key)
        requests[key] = r
        t = totals[name]
        t["calls"] += 1
        t["accepted"] += int(r["accepted"])
        if r["topic"] in ("petition", "review_vote"):
            civic[name][r["topic"]] += int(r["accepted"])
        t["transport"] += r["status"] == "transport"
        t["unknown"] += r["status"] == "unknown"
        if r["response_hash"]:
            digests.add(r["response_hash"])
            t["digests"] += 1
        if r["input"] == "":
            check(r["accepted"] == "0" and int(r["bound_nusd"]) > 0, key)
            t["retained"] += int(r["bound_nusd"])
            continue
        t["metered"] += 1
        t["rejected"] += r["accepted"] == "0"
        for k in ("input", "output", "written", "cached"):
            t[k] += int(r[k])
        peak = (
            300 * (int(r["input"]) + int(r["written"]))
            + 6 * int(r["cached"])
            + 1200 * int(r["output"])
        )
        when = datetime.fromisoformat(r["utc"])
        rush = when.weekday() < 5 and when.hour in (1, 2, 3, 6, 7, 8, 9)
        price = peak if rush else peak // 2
        check(peak == int(r["bound_nusd"]) and price == int(r["estimate_nusd"]), key)
        t["estimate"] += price
        if r["topic"] == "reactor":
            t["reactor_cost"] += price
        t["peak"] += peak
    linked, events = set(), set()
    for a in rows(folder, "actions.csv"):
        key = a["request"]
        r = requests[key]
        check(
            r["trial"] == a["trial"] and r["accepted"] == "1" and r["topic"] == "reactor",
            key,
        )
        check(0 <= int(r["tick"]) < int(a["event_tick"]) <= 1440, key)
        check(key not in linked and a["event_id"] not in events, key)
        linked.add(key)
        events.add(a["event_id"])
        totals[a["trial"]]["links"] += 1
        totals[a["trial"]][a["kind"] + "_observed"] += 1
        totals[a["trial"]][a["kind"] + "_verbatim"] += int(a["verbatim"])
    for name, r in table.items():
        source = root / name
        check(trial_dir(root, name).name == name, "unexpected trial path")
        ledger = source / "budget.jsonl"
        digest = sha256(ledger.read_bytes()).hexdigest() if ledger.exists() else ""
        check(digest == r["ledger_sha256"], name)
        if r.get("summary_sha256"):
            summaries = list((source / "isolated").glob("*.json"))
            check(
                len(summaries) == 1
                and sha256(summaries[0].read_bytes()).hexdigest() == r["summary_sha256"],
                name,
            )
        # These two diagnostics are computed solely from the verified request and event links.
        for k in (set(totals[name]) - {"reactor_cost", "links"}) | {
            "calls",
            "accepted",
            "estimate",
            "peak",
            "retained",
        }:
            check(count(r, k) == totals[name][k], (name, k))
        if count(r, "frames") and "alternating" in r:
            for prefix in ("", "outside_"):
                check(
                    sum(count(r, prefix + k) for k in LONG_CHATS)
                    == count(r, prefix + "three_plus"),
                    (name, prefix, "three_plus"),
                )
                stages = [
                    count(r, prefix + k) for k in ("contacts", "opened", "answered", "third_turn")
                ]
                check(
                    stages == sorted(stages, reverse=True) and stages[-1] >= 0,
                    (name, prefix, "contacts"),
                )
        if count(r, "frames") and "topic_pairs" in r:
            check(count(r, "model_motions") <= civic[name]["petition"], (name, "petition"))
            check(
                count(r, "model_review_votes") <= civic[name]["review_vote"], (name, "review_vote")
            )
            if line := check_continuity(r):
                included = "纳入配对候选" if r["included"] == "True" else "未纳入配对"
                details.append(f"{line}\n  {included}  {model_cost(totals[name])}")
        if r["sample"] != "separate" and count(r, "frames") and r["arm"] != "before":
            for k in (
                "walk",
                "visit",
                "talk",
                "rest",
                "partner",
                "wording",
                "resume",
                "invite",
                "report",
                "start_activity",
            ):
                check(
                    count(r, k + "_observed") == totals[name][k + "_observed"],
                    (name, k),
                )
    all_counts = sum(totals.values(), Counter())
    for k in (
        "calls",
        "accepted",
        "metered",
        "rejected",
        "transport",
        "digests",
        "unknown",
        "input",
        "output",
        "cached",
        "written",
    ):
        check(report[k] == all_counts[k], k)
    check(len(digests) == report["unique_ids"], "IDs")
    check(all_counts["estimate"] / 1e9 == report["estimate_usd"], "estimate")
    if not partial:
        check(
            not pool and not report["excluded_locked"] and not report["unmatched_requests"],
            "incomplete audit",
        )
        check(used / 1e9 == report["bound_usd"], "budget drift")
    check(report["unmatched_requests"] <= len(pool), "unmatched count")
    check(
        (all_counts["peak"] + all_counts["retained"] + round(report["unmatched_usd"] * 1e9)) / 1e9
        == report["bound_usd"]
        <= report["budget_usd"]
        == ceiling / 1e9,
        "budget",
    )
    included = {k: r for k, r in table.items() if r["included"] == "True"}
    for r in included.values():
        check(count(r, "ticks") == 1440 and not count(r, "skipped"), r["trial"])
    primary = paired(report["comparisons"], SEEDS, included)
    replication = paired(report["replication"], REPLICATION, included)
    if "including_fallback" in report:
        paired(
            report["including_fallback"],
            SEEDS,
            {k: r for k, r in table.items() if count(r, "frames") and r["sample"] == "primary"},
        )
    if details:
        print("各场五日观测（回执含措辞变更，关键词只验证轮次）")
        print(*details, sep="\n")
    for sample, lines in (("primary", primary), ("replication", replication)):
        if lines:
            print(
                f"{'Partial' if partial else 'Final'} {sample} paired means (pp = percentage points)"
            )
            print(*lines, sep="\n")
    print(
        f"OK: {len(data)} trials, {len(requests)} requests, {len(linked)} links, paired estimates and budget."
    )
    print(
        "This verifies internal consistency. Provider invoices and private frames are outside this check."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", required=True)
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    check(args.study, "AI_STUDY required")
    verify(trial_dir(Path(__file__).resolve().parents[2], "study", args.study).parent, args.partial)
