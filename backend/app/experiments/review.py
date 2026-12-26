"""Offline one-variable proposals. A review exports diffs and never writes live code."""

import json
from dataclasses import dataclass, field, replace
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path

from app.agent import goals, social_policy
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


def _setting(parameter):
    if parameter == "repeat_hours":
        return goals, goals.DEFAULT_REPEAT_HOURS, "DEFAULT_REPEAT_HOURS = ", (1, 72)
    limits = {"report_weight": (36, 72), "repeat_weight": (12, 60)}
    if parameter not in limits:
        raise ValueError("Unknown social parameter")
    return (
        social_policy,
        getattr(social_policy.SocialPolicy(), parameter),
        f"    {parameter}: int = ",
        limits[parameter],
    )


def _diff(value, reverse=False, *, parameter="repeat_hours"):
    module, default, prefix, (low, high) = _setting(parameter)
    if type(value) is not int or not low <= value <= high or value == default:
        raise ValueError("Invalid candidate")
    source = Path(module.__file__).read_text(encoding="utf-8")
    old = f"{prefix}{default}\n"
    if source.count(old) != 1:
        raise ValueError("Policy source changed")
    changed = source.replace(old, f"{prefix}{value}\n")
    filename = module.__name__.split(".")[-1] + ".py"
    before, after = (changed, source) if reverse else (source, changed)
    return "".join(
        unified_diff(
            before.splitlines(True),
            after.splitlines(True),
            fromfile=f"a/backend/app/agent/{filename}",
            tofile=f"b/backend/app/agent/{filename}",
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
        if item.get("control_changes") != [] or item.get("control_score_changes") != []:
            reasons.add("unstable_baseline")
        scores = item["metrics"]
        if scores["unsupported"][1] != 0:
            reasons.add("unverified_disclosure")
        if scores["reports"][0] and not scores["reports"][1]:
            reasons.add("lost_disclosure_sample")
        for name in ("partner_pairs", "recovered", "productive", "initiators", "venues"):
            if scores[name][1] < scores[name][0]:
                reasons.add(name + "_regression")
        before, after = scores["repeated_outings"]
        if after > before:
            reasons.add("more_repeats")
        old, new = scores["fulfilled"]
        if new - after < old - before:
            reasons.add("lost_unique_outings")
        if split == "optimization":
            improvement += (
                before
                - after
                + scores["productive"][1]
                - scores["productive"][0]
                + (new - after)
                - (old - before)
            )
    if not training or not held:
        reasons.add("missing_split")
    if improvement <= 0:
        reasons.add("no_demonstrated_gain")
    return sorted(reasons)


@dataclass
class Review:
    value: int
    pairs: list
    parameter: str = "repeat_hours"
    status: str = field(default="pending", init=False)
    reviewer: str = field(default="", init=False)
    _signature: str = field(init=False, repr=False)

    def signature(self):
        data = json.dumps(
            [self.parameter, self.value, self.pairs, _diff(self.value, parameter=self.parameter)],
            sort_keys=True,
        )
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
            parameter=self.parameter,
            value=self.value,
            patch=_diff(self.value, parameter=self.parameter),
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
            (out / f"{name}.patch").write_bytes(
                _diff(self.value, reverse, parameter=self.parameter).encode()
            )
        return out


async def evaluate(engine, *, optimization, holdout, steps, value, parameter="repeat_hours"):
    """Each case is a (checkpoint, subject_id) tuple. Never train on holdouts."""
    _diff(value, parameter=parameter)
    _, default, _, _ = _setting(parameter)
    pairs = []
    for split, cases in (("optimization", optimization), ("holdout", holdout)):
        for checkpoint, subject in cases:
            runs = []
            for setting in (default, default, value):
                config = social_policy.SocialPolicy()
                if parameter != "repeat_hours":
                    config = replace(config, **{parameter: setting})
                override = social_policy.policy.set(config)
                token = goals.repeat_hours.set(
                    setting if parameter == "repeat_hours" else goals.DEFAULT_REPEAT_HOURS
                )
                try:
                    runs.append(
                        await run_trial(
                            engine,
                            checkpoint,
                            version=f"{parameter}-{setting}",
                            steps=steps,
                            subject=subject,
                        )
                    )
                finally:
                    goals.repeat_hours.reset(token)
                    social_policy.policy.reset(override)
            control = compare(runs[0], runs[1])
            pairs.append(
                dict(
                    split=split,
                    issues=diagnose(runs[0].scores),
                    control_changes=control["changes"],
                    control_score_changes=sorted(
                        k for k, (a, b) in control["metrics"].items() if a != b
                    ),
                    **compare(runs[0], runs[2]),
                )
            )
    return Review(value, pairs, parameter)
