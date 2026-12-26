"""Offline one-variable proposals. A review exports diffs and never writes live code."""

import json
from dataclasses import dataclass, field
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path

from app.agent import goals
from app.experiments.replay import compare, run_trial


def diagnose(scores):
    issues = []
    if scores["unsupported"]:
        issues.append("unverified_disclosure")
    if not scores["reports"]:
        issues.append("no_disclosure_sample")
    if scores["repeated_outings"]:
        issues.append("repeated_outings")
    if scores["obstacles"] > scores["recovered"]:
        issues.append("unrecovered_plans")
    if not scores["partner_pairs"]:
        issues.append("no_social_contact")
    return issues


def propose(scores):
    """Only the duration of the repeat penalty can be changed."""
    issues = diagnose(scores)
    if "unverified_disclosure" in issues or "repeated_outings" not in issues:
        return None
    return min(goals.DEFAULT_REPEAT_HOURS + 12, 72) if goals.DEFAULT_REPEAT_HOURS < 72 else None


def _diff(hours, reverse=False):
    if type(hours) is not int or not goals.DEFAULT_REPEAT_HOURS < hours <= 72:
        raise ValueError("Invalid cooldown")
    source = Path(goals.__file__).read_text(encoding="utf-8")
    old = f"DEFAULT_REPEAT_HOURS = {goals.DEFAULT_REPEAT_HOURS}\n"
    if source.count(old) != 1:
        raise ValueError("Policy source changed")
    changed = source.replace(old, f"DEFAULT_REPEAT_HOURS = {hours}\n")
    before, after = (changed, source) if reverse else (source, changed)
    return "".join(
        unified_diff(
            before.splitlines(True),
            after.splitlines(True),
            fromfile="a/backend/app/agent/goals.py",
            tofile="b/backend/app/agent/goals.py",
        )
    )


def gate(pairs):
    """Evaluation rules stay outside the candidate. Preserve non-repeated outcomes."""
    training = set()
    held = set()
    improvement = 0
    reasons = set()
    for item in pairs:
        split = item["split"]
        if split not in ("optimization", "holdout"):
            raise ValueError("Unknown split")
        dataset = training if split == "optimization" else held
        key = item["checkpoint"]
        if key in training or key in held:
            raise ValueError("Checkpoint reused")
        dataset.add(key)
        if item.get("control_changes") != []:
            reasons.add("unstable_baseline")
        scores = item["metrics"]
        if scores["unsupported"][1] != 0:
            reasons.add("unverified_disclosure")
        if scores["reports"][0] and not scores["reports"][1]:
            reasons.add("lost_disclosure_sample")
        for name in ("partner_pairs", "recovered"):
            if scores[name][1] < scores[name][0]:
                reasons.add(name + "_regression")
        before, after = scores["repeated_outings"]
        if after > before:
            reasons.add("more_repeats")
        old, new = scores["fulfilled"]
        if new - after < old - before:
            reasons.add("lost_unique_outings")
        if split == "optimization":
            improvement += before - after
    if not training or not held:
        reasons.add("missing_split")
    if improvement <= 0:
        reasons.add("no_demonstrated_gain")
    return sorted(reasons)


@dataclass
class Review:
    hours: int
    pairs: list
    status: str = field(default="pending", init=False)
    reviewer: str = field(default="", init=False)
    _signature: str = field(init=False, repr=False)

    def signature(self):
        data = json.dumps([self.hours, self.pairs, _diff(self.hours)], sort_keys=True)
        return sha256(data.encode()).hexdigest()

    def __post_init__(self):
        self._signature = self.signature()

    def report(self):
        if self._signature != self.signature():
            raise ValueError("Evidence or patch changed")
        return dict(
            id=self._signature,
            status=self.status,
            reviewer=self.reviewer,
            blocked_by=gate(self.pairs),
            pairs=self.pairs,
            patch=_diff(self.hours),
        )

    def decide(self, *, approve: bool, reviewer: str):
        if self.status != "pending" or not reviewer.strip() or type(approve) is not bool:
            raise ValueError("Expected a pending review and named reviewer")
        if approve and self.report()["blocked_by"]:
            raise ValueError("Candidate failed evaluation")
        self.status = "approved" if approve else "rejected"
        self.reviewer = reviewer.strip()

    def export(self, directory: Path):
        report = self.report()
        if self.status != "approved" or report["blocked_by"]:
            raise ValueError("Approval required")
        out = directory / self._signature
        out.mkdir(parents=True, exist_ok=False)
        (out / "review.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        for name, reverse in (("apply", False), ("rollback", True)):
            (out / f"{name}.patch").write_bytes(_diff(self.hours, reverse).encode())
        return out


async def evaluate(engine, *, optimization, holdout, steps, hours):
    """Each case is a (checkpoint, subject_id) tuple. Never train on holdouts."""
    _diff(hours)
    pairs = []
    for split, cases in (("optimization", optimization), ("holdout", holdout)):
        for checkpoint, subject in cases:
            runs = []
            for value in (goals.DEFAULT_REPEAT_HOURS, goals.DEFAULT_REPEAT_HOURS, hours):
                token = goals.repeat_hours.set(value)
                try:
                    runs.append(
                        await run_trial(
                            engine,
                            checkpoint,
                            version=f"repeat-{value}h",
                            steps=steps,
                            subject=subject,
                        )
                    )
                finally:
                    goals.repeat_hours.reset(token)
            pairs.append(
                dict(
                    split=split,
                    issues=diagnose(runs[0].scores),
                    control_changes=compare(runs[0], runs[1])["changes"],
                    **compare(runs[0], runs[2]),
                )
            )
    return Review(hours, pairs)
