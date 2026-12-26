"""Private run inputs. Only snapshot_summary is suitable for diagnostics."""

from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import TYPE_CHECKING

from app.infra.settings import get_settings

if TYPE_CHECKING:
    from app.store.models import SimulationRun

_ROOT = ContextVar[Path | None]("scenario_snapshot", default=None)
_TREES: dict[str, TemporaryDirectory] = {}
_LOCK = Lock()
_PROMPTS = Path(__file__).parents[1] / "agent" / "prompts"
_KEY = "run_snapshot"
_INPUTS = {
    "scenario.yml",
    "world.yml",
    "director.yml",
    "director_prompt.md",
    "activities.yml",
    "object_types.yml",
    "rules.yml",
    "ui.yml",
    "visuals.yml",
    "constitution.md",
    "manifest.yml",
    "world-map.json",
    "ue-layout.json",
    "agent.yml",
    "initial.yml",
    "relations.yml",
    "appearance.yml",
    "bio.md",
    "prompt.md",
    "system.md",
    "planner.md",
    "reflector.md",
}
_ERROR = "Run configuration is damaged or unsupported. Restore its archived version or migrate explicitly."


class RunSnapshotError(ValueError):
    pass


def effective_root(project_root: Path) -> Path:
    return _ROOT.get() or project_root


def prompt_path(path: Path) -> Path:
    root = _ROOT.get()
    return root / "backend/app/agent/prompts" / path.name if root else path


def _model_settings() -> dict:
    return get_settings().model_dump(
        include={
            "agent_backend",
            "decision_tools_enabled",
            "agent_learning_enabled",
            "agent_budget_usd",
            "llm_provider",
            "llm_model",
            "llm_enable_thinking",
            "llm_thinking_budget",
            "anthropic_model",
            "director_backend",
            "director_agent_model",
            "director_decision_interval",
            "director_auto_intervention_enabled",
        }
    )


def _digest(data: dict) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _identity(run: SimulationRun) -> dict:
    return {
        "version": 1,
        "scenario_type": run.scenario_type,
        "world_seed": run.world_seed or 0,
        "tick_minutes": run.tick_minutes,
    }


def freeze_configuration(run: SimulationRun, bundle_root: Path) -> None:
    from app.scenario.bundle_registry import get_scenario_bundle_registry

    files = {}
    if _KEY in (run.metadata_json or {}):
        raise RunSnapshotError("A frozen configuration cannot be overwritten")
    registry = get_scenario_bundle_registry()
    default = registry.get_bundle(registry.get_default_scenario_id())
    if default and default.root != bundle_root:
        for filename in ("world.yml", "director.yml"):
            fallback = default.root / filename
            if not (bundle_root / filename).exists() and fallback.is_file():
                prefix = "scenarios/" + default.root.name + "/"
                files[prefix + "scenario.yml"] = default.manifest_path.read_text(encoding="utf-8")
                files[prefix + filename] = fallback.read_text(encoding="utf-8")
    sources = [
        (bundle_root, Path("scenarios") / bundle_root.name),
        (_PROMPTS, Path("backend/app/agent/prompts")),
    ]
    if not (bundle_root / "agents").exists():
        sources.append((get_settings().project_root / "agents", Path("agents")))
    for source, prefix in sources:
        for path in source.rglob("*"):
            relative = path.relative_to(source)
            if path.name not in _INPUTS and not {"skills", "policies"}.intersection(relative.parts):
                continue
            if path.suffix not in {".md", ".yml", ".yaml", ".json"} or any(
                part.startswith(".") for part in relative.parts
            ):
                continue
            if not path.is_file() or not path.resolve().is_relative_to(source.resolve()):
                raise RunSnapshotError(_ERROR)
            files[(prefix / relative).as_posix()] = path.read_text(encoding="utf-8")
    required = {
        f"backend/app/agent/prompts/{name}.md" for name in ("system", "planner", "reflector")
    }
    required.add(f"scenarios/{bundle_root.name}/scenario.yml")
    if not required.issubset(files):
        raise RunSnapshotError(_ERROR)
    data = {**_identity(run), "models": _model_settings(), "files": files}
    run.metadata_json = {**(run.metadata_json or {}), _KEY: {"digest": _digest(data), "data": data}}


def _verified(run: SimulationRun) -> dict | None:
    metadata = run.metadata_json or {}
    if _KEY not in metadata:
        return None
    snapshot = metadata[_KEY]
    if isinstance(snapshot, dict) and isinstance(data := snapshot.get("data"), dict):
        if (
            all(data.get(k) == v for k, v in _identity(run).items())
            and isinstance(data.get("models"), dict)
            and isinstance(data.get("files"), dict)
            and snapshot.get("digest") == _digest(data)
        ):
            return snapshot
    raise RunSnapshotError(_ERROR)


def snapshot_summary(run: SimulationRun) -> dict:
    try:
        snapshot = _verified(run)
    except RunSnapshotError:
        return {"status": "invalid"}
    if snapshot is None:
        return {"status": "legacy"}
    current = _model_settings()
    return {
        "status": "frozen",
        **_identity(run),
        "digest": snapshot["digest"],
        "model_drift": sorted(
            k for k, v in current.items() if snapshot["data"]["models"].get(k) != v
        ),
    }


def _materialize(snapshot: dict) -> Path:
    digest = snapshot["digest"]
    with _LOCK:
        if digest in _TREES:
            return Path(_TREES[digest].name)
        tree = TemporaryDirectory(prefix="trumanworld-")
        root = Path(tree.name)
        try:
            for name, content in snapshot["data"]["files"].items():
                target = root / name
                if not target.resolve().is_relative_to(root) or not isinstance(content, str):
                    raise RunSnapshotError(_ERROR)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8", newline="\n")
        except Exception:
            tree.cleanup()
            raise
        _TREES[digest] = tree
        return root


@contextmanager
def frozen_run(run: SimulationRun):
    snapshot = _verified(run)
    root = _materialize(snapshot) if snapshot is not None else None
    token = _ROOT.set(root)
    try:
        yield root
    finally:
        _ROOT.reset(token)
