"""Check a finished packaged Live run using the UE clock and optional process samples."""

import argparse
import json
import math
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import median

from director_benchmark import events, latency


def samples(values):
    result = dict(
        count=len(values),
        first=values[0],
        peak=max(values),
        last=values[-1],
        delta=round(values[-1] - values[0], 3),
    )
    # Exclude initial asset loading when comparing sustained memory levels.
    if len(values) >= 18:
        result["median_delta_last6_vs_samples7_12"] = round(
            median(values[-6:]) - median(values[6:12]), 3
        )
    return result


def check(folder, min_seconds=0, max_gap=60, verify_reconnect=False):
    counts = Counter()
    process = {}
    ticks = []
    rss, textures = [], []
    window_ms = []
    last_sample = None
    version = None
    elapsed_samples, private, working = [], [], []
    start = previous = done = None
    paused = False
    gap = longest = paused_s = 0
    failures = set()
    http_ms = []
    outages = []
    for row in events(folder):
        event = row["event"]
        counts[event] += 1
        if event == "run.start":
            version = row.get("package_version")
            min_seconds = max(min_seconds, row["duration_s"])
        elif event == "live.received":
            http_ms.append(row["http_latency_ms"])
        elif event == "live.disconnected":
            outages.append(row.get("http_status"))
        elif event == "process.health" and "working_mb" in row:
            for key, series in zip(
                ("elapsed_s", "private_mb", "working_mb"),
                (elapsed_samples, private, working),
            ):
                if key == "private_mb" and key not in row:
                    continue
                value = row[key]
                if (
                    type(value) not in (float, int)
                    or not math.isfinite(value)
                    or value < 0
                ):
                    raise ValueError(f"invalid {key}")
                series.append(value)
            if len(elapsed_samples) > 1 and elapsed_samples[-1] <= elapsed_samples[-2]:
                raise ValueError("memory clock did not advance")
        elif event == "process.end":
            process = row
        elif event == "run.end" and not row["ok"]:
            failures.add(event)
        code = row.get("code")
        if code == "TW_TOWN_HEALTH":
            rss.append(row["rss_mib"])
            textures.append(row["texture_mib"])
            if "frames" in row:
                if last_sample:
                    frames = row["frames"] - last_sample["frames"]
                    seconds = row["seconds"] - last_sample["seconds"]
                    if frames <= 0 or seconds <= 0:
                        raise ValueError("invalid UE frame window")
                    window_ms.append(round(seconds * 1000 / frames, 3))
                last_sample = row
        if code not in ("TW_LIVE_APPLIED", "TW_LIVE_DONE"):
            continue
        now = datetime.strptime(row["engine_time"], "%Y.%m.%d-%H.%M.%S:%f")
        if previous is not None:
            interval = (now - previous).total_seconds()
            if interval < 0 or done:
                raise ValueError("out-of-order Live events")
            if paused:
                paused_s += interval
            else:
                # Same-tick repaints must not hide a stalled simulation.
                gap += interval
                longest = max(longest, gap)
        previous = now
        if code == "TW_LIVE_DONE":
            done = now
            if not ticks or ticks[-1] != row["tick"] or paused:
                failures.add("invalid_final_state")
            continue
        start = start or now
        paused = row["status"] == "paused"
        if not paused and row["status"] != "running":
            failures.add("unexpected_status")
        if ticks and row["tick"] < ticks[-1]:
            failures.add("tick_regression")
        if not ticks or row["tick"] > ticks[-1]:
            gap = 0
        ticks.append(row["tick"])

    if (
        not start
        or not done
        or any(counts[name] != 1 for name in ("run.start", "process.end", "run.end"))
    ):
        raise ValueError("incomplete or mixed Live runs")
    elapsed = (done - start).total_seconds()
    if elapsed < min_seconds:
        failures.add("short_run")
    if longest > max_gap or ticks[-1] <= ticks[0]:
        failures.add("stalled")
    if not process["ok"] or process["exit_code"] != 0 or process["errors"]:
        failures.add("process")
    if (
        not process["routes_ok"]
        or process["route_blocks"]
        or process["unresolved_routes"]
    ):
        failures.add("routes")
    if verify_reconnect:
        from live_demo import verify_reconnect as verify_recovery

        if outages != [503, 503]:
            failures.add("unexpected_outages")
        else:
            try:
                verify_recovery(folder / "events.jsonl")
            except RuntimeError:
                failures.add("recovery")
    elif outages:
        failures.add("live.disconnected")
    for name in ("live.ack_timeout", "live.rejected", "live.publish_failed"):
        if counts[name]:
            failures.add(name)
    report = dict(
        run=folder.name,
        package_version=version,
        ok=not failures,
        failures=sorted(failures),
        elapsed_s=elapsed,
        paused_s=round(paused_s, 3),
        max_gap_s=round(longest, 3),
        applied=len(ticks),
        first_tick=ticks[0],
        last_tick=ticks[-1],
        advances=sum(a < b for a, b in zip(ticks, ticks[1:])),
        warnings=process["warnings"],
        errors=process["errors"],
        route_blocks=process["route_blocks"],
        unresolved_routes=len(process["unresolved_routes"]),
        bridge={k: v for k, v in counts.items() if k.startswith("live.")},
    )
    if http_ms:
        report["http_latency_ms"] = latency(http_ms)
        report["http_latency_ms"].update(
            peak=max(http_ms), over_3s=sum(x > 3000 for x in http_ms)
        )
    if window_ms:
        report["window_mean_frame_ms"] = latency(window_ms)
    if rss:
        report["rss_mib"] = samples(rss)
        report["texture_mib"] = samples(textures)
    if elapsed_samples:
        report["memory"] = dict(
            span_s=round(elapsed_samples[-1] - elapsed_samples[0], 3),
            working_mb=samples(working),
        )
        if private:
            report["memory"]["private_mb"] = samples(private)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--min-seconds", type=int, default=0)
    parser.add_argument("--max-gap", type=int, default=60)
    parser.add_argument(
        "--verify-reconnect",
        action="store_true",
        help="Require exactly the two injected 503s and a verified recovery",
    )
    args = parser.parse_args()
    if args.min_seconds < 0 or args.max_gap <= 0:
        parser.error("expected nonnegative minimum seconds and a positive gap")
    try:
        result = check(**vars(args))
    except (OSError, KeyError, ValueError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))
    if not result["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
