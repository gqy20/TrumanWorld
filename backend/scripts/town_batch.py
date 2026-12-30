"""Manage isolated resident studies. Only a new, explicitly enabled trial can spend."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from contextlib import closing, contextmanager
from datetime import datetime, UTC
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import tomllib

import psutil

from scripts.town_api import require_local_run
from scripts.town_study import ARMS, COST_SCALE, MODEL, audit, read_pool, require
from scripts.town_trial import trial_dir

ROOT = Path(__file__).resolve().parents[2]


def validate(plan):
    require(
        set(plan) == {"model", "steps", "seeds", "groups", "concurrency", "budget_usd"},
        "Invalid plan fields",
    )
    for key in ("steps", "concurrency", "budget_usd"):
        require(type(plan[key]) is int, f"Invalid {key}")
    require(
        plan["steps"] in (1, 24, 288, 312, 1440) and 1 <= plan["concurrency"] <= 8,
        "Invalid steps or concurrency",
    )
    for key in ("groups", "seeds"):
        values = plan[key]
        require(
            isinstance(values, list)
            and values
            and all(
                (type(v) is int and 0 <= v < 2**31)
                if key == "seeds"
                else (isinstance(v, str) and v in ARMS)
                for v in values
            )
            and len(set(values)) == len(values),
            f"Invalid {key}",
        )
    paid = plan["groups"] != ["offline"]
    require(plan["model"] == (MODEL if paid else "offline"), "Unexpected model")
    require(1 <= plan["budget_usd"] <= 10 if paid else plan["budget_usd"] == 0, "Invalid budget")
    return [f"{arm}-{seed}" for seed in plan["seeds"] for arm in plan["groups"]]


def state(path):
    if not path.exists():
        return {"state": "pending"}

    def progress(status, **fields):
        tick = max(
            (int(p.stem) for p in (path / "isolated").glob("*/[0-9][0-9][0-9][0-9].json")),
            default=None,
        )
        return dict(state=status, tick=tick, **fields)

    worker = path / "worker.json"
    if worker.exists():
        try:
            info = json.loads(worker.read_bytes())
            process = psutil.Process(info["pid"])
            if process.create_time() == info["started"] and process.is_running():
                return progress(
                    "running", pid=process.pid, seconds=int(time.time() - info["started"])
                )
        except (FileNotFoundError, psutil.NoSuchProcess):
            pass
        except (psutil.AccessDenied, KeyError, ValueError, TypeError):
            return {"state": "unknown"}
        if worker.exists():
            return progress("interrupted")
    if (path / "active.lock").exists():
        return progress("locked")
    summaries = list((path / "isolated").glob("*.json"))
    if len(summaries) == 1:
        result = json.loads(summaries[0].read_bytes())
        return dict(
            state="completed",
            tick=result["tick"],
            seconds=result["elapsed_s"],
            fallback=bool(result["usage"].get("skipped")),
        )
    if list((path / "isolated").glob("*/1440.json")):
        return {"state": "frames_only", "tick": 1440}
    return progress("interrupted")


def budget(root):
    ceiling, used, entries = read_pool(root)
    return dict(
        requests=len(entries),
        unsettled=sum(p is None for _, p in entries.values()),
        ceiling_usd=ceiling / COST_SCALE,
        occupied_usd=used / COST_SCALE,
        held_usd=sum(h for h, p in entries.values() if p is None) / COST_SCALE,
        remaining_usd=(ceiling - used) / COST_SCALE,
    )


@contextmanager
def controller(root):
    # SQLite releases the exclusive lock even if the scheduler is killed.
    root.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(root / "scheduler.sqlite", timeout=0)) as db:
        db.execute("BEGIN EXCLUSIVE")
        yield


def emit(**fields):
    print(json.dumps(dict(utc=datetime.now(UTC).isoformat(), **fields)), flush=True)


def run_one(root, plan, name):
    arm, seed = name.split("-")
    require(arm != "before", "Historical baseline is read-only")
    path = root / name
    path.mkdir()
    command = [
        sys.executable,
        "-X",
        "utf8",
        "-m",
        "scripts.town_trial",
        "--study",
        root.name,
        "--trial",
        name,
        "--mode",
        ARMS[arm],
        "--seed",
        seed,
        "--steps",
        str(plan["steps"]),
        "--focus",
        "blind" if arm == "blind" else "on",
        "--budget-usd",
        str(plan["budget_usd"] or 1),
    ]
    emit(trial=name, state="starting")
    with (path / "run.log").open("xb") as stream:
        result = subprocess.run(
            command, cwd=ROOT / "backend", stdout=stream, stderr=subprocess.STDOUT
        )
    if not result.returncode and state(path).get("fallback"):
        (root / "stop.request").touch()
        emit(trial=name, state="draining", reason="budget or circuit breaker")
    emit(trial=name, exit_code=result.returncode)
    return result.returncode


def dispatch(root, plan, pending):
    stop = root / "stop.request"
    todo = iter(pending)
    failed = False
    with ThreadPoolExecutor(max_workers=plan["concurrency"]) as pool:
        running = set()
        while True:
            while not failed and not stop.exists() and len(running) < plan["concurrency"]:
                name = next(todo, None)
                if name is None:
                    break
                running.add(pool.submit(run_one, root, plan, name))
            if not running:
                break
            done, running = wait(running, return_when=FIRST_COMPLETED)
            for task in done:
                if task.result():
                    failed = True
    return not failed


def manage(root, args):
    action = args.action
    if action == "budget":
        require(root.is_dir(), "Unknown study")
        emit(**budget(root))
        return
    if action == "stop":
        require(root.is_dir(), "Unknown study")
        (root / "stop.request").touch()
        emit(state="draining", study=root.name)
        return
    saved = root / "plan.json"
    manifest = json.loads(saved.read_bytes()) if saved.exists() else None
    label = args.plan or (manifest["name"] if manifest else root.name)
    trial_dir(ROOT, label)
    config = ROOT / "experiments" / f"{label}.toml"
    if manifest and not args.plan:
        plan = manifest["plan"]
    elif config.is_file():
        plan = tomllib.loads(config.read_text(encoding="utf8"))
    else:
        require(
            action == "status" and root.is_dir() and not args.plan,
            "No plan. Set AI_PLAN to a name in experiments/",
        )
        plan = None
    names = (
        validate(plan)
        if plan
        else sorted(p.name for p in root.iterdir() if p.is_dir() and (p / "isolated").exists())
    )
    states = {name: state(root / name) for name in names}
    pending = [
        name
        for name, s in states.items()
        if s["state"] == "pending" and not name.startswith("before-")
    ]
    money = budget(root)
    emit(
        study=root.name,
        plan=plan,
        worlds=len(names),
        counts=dict(Counter(s["state"] for s in states.values())),
        stop_requested=(root / "stop.request").exists(),
        budget=money,
        trials=states,
    )
    if action in ("plan", "status"):
        return
    paid = any(not name.startswith("offline-") for name in pending)
    if plan["budget_usd"] and not args.paid:
        emit(state="preview", pending=pending, reason="AI_PAID=1 required")
        return
    if paid:
        require_local_run()
    require(
        not any(s["state"] in ("running", "unknown") for s in states.values()),
        "Workers still running",
    )
    if action == "batch":
        require(not root.exists() or not any(root.iterdir()), "Existing study. Use town-resume")
    else:
        require(root.is_dir(), "No study to resume")
    if args.budget_usd is not None:
        require(args.budget_usd == plan["budget_usd"], "Budget differs from plan")
    if paid and money["ceiling_usd"]:
        require(
            money["ceiling_usd"] == plan["budget_usd"] and money["remaining_usd"] > 0,
            "Check shared budget",
        )
    if not pending:
        emit(state="nothing_pending")
        return
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    with controller(root):
        entry = dict(name=label, plan=plan, revision=revision)
        if saved.exists():
            previous = json.loads(saved.read_bytes())
            if previous["name"] == label:
                require(previous == entry, "Plan or source revision changed")
            else:
                require(
                    action == "resume" and not set(names) & set(validate(previous["plan"])),
                    "Overlapping plans",
                )
        snapshot = root / f"plan-{label}.json"
        if snapshot.exists():
            require(json.loads(snapshot.read_bytes()) == entry, "Plan or source revision changed")
        else:
            with snapshot.open("x", encoding="utf8") as f:
                json.dump(entry, f, indent=2)
        temp = root / "plan.tmp"
        temp.write_bytes(snapshot.read_bytes())
        temp.replace(saved)
        if action == "resume":
            (root / "stop.request").unlink(missing_ok=True)
        ok = dispatch(root, plan, pending)
        partial = (
            not ok
            or (root / "stop.request").exists()
            or any(state(root / name)["state"] != "completed" for name in names)
        )
        partial = partial or any(root.glob("*/active.lock")) or any(root.glob("*/worker.json"))
        if not any(root.glob("*/isolated")):
            require(ok, "No world started. Check run.log")
            emit(state="stopped")
            return
        result = audit(root, partial=partial)
        emit(state="reported", partial=partial, calls=result["calls"], budget=budget(root))
        require(ok, "Trial failed. Inspect the trial run.log")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "batch", "status", "budget", "stop", "resume"))
    parser.add_argument("--study", required=True)
    parser.add_argument("--plan", default="")
    parser.add_argument("--paid", action="store_true")
    parser.add_argument("--budget-usd", type=int)
    args = parser.parse_args()
    try:
        require(args.study, "AI_STUDY required")
        manage(trial_dir(ROOT, "study", args.study).parent, args)
    except (OSError, ValueError, sqlite3.Error) as e:
        parser.error(str(e))
