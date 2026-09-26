"""Benchmark a /v1/systemone endpoint (local laya or hosted Jev) with a payload file.

Stdlib only. Reproduces the sequential / concurrent numbers in
docs/operations/JEV_LOCAL_DEPLOYMENT.md:

    python scripts/jev-local/make_payload.py --state-tokens 2048 --out /tmp/p.json
    python scripts/jev-local/bench_http.py --payload /tmp/p.json --reps 12
    python scripts/jev-local/bench_http.py --payload /tmp/p.json --reps 24 --workers 4
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor


def pct(values: list[float], p: int) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * p / 100))]


def timed_post(url: str, request: dict) -> tuple[float, dict]:
    data = json.dumps(request).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    start = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as resp:
        body = json.loads(resp.read())
    return (time.perf_counter() - start) * 1000, body


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8791/v1/systemone")
    parser.add_argument("--payload", required=True)
    parser.add_argument("--reps", type=int, default=12)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()

    with open(args.payload) as f:
        request = json.load(f)

    timed_post(args.url, request)  # warmup

    if args.workers == 1:
        latencies, last = [], None
        for _ in range(args.reps):
            ms, last = timed_post(args.url, request)
            latencies.append(ms)
        answer = last["answers"].get("next_action", {})
        print(f"sequential x{args.reps}: P50={pct(latencies, 50):.0f}ms P95={pct(latencies, 95):.0f}ms "
              f"input_tokens={last['usage'].get('input_tokens')} "
              f"next_action={answer.get('choice')}")
        return

    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        latencies = [ms for ms, _ in pool.map(lambda _: timed_post(args.url, request), range(args.reps))]
    wall = (time.perf_counter() - start) * 1000
    print(f"{args.reps} reqs / {args.workers} workers: wall={wall:.0f}ms "
          f"throughput={args.reps / (wall / 1000):.2f} req/s per-req P50={pct(latencies, 50):.0f}ms")


if __name__ == "__main__":
    main()
