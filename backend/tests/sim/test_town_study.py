"""Regression checks for the published cross-day comparisons."""

import csv
from datetime import UTC, datetime, timedelta
from io import StringIO
import json

import pytest

from scripts.town_study import (
    CafeHours,
    MODEL,
    CONFIRM,
    REUNION,
    TOMORROW,
    decisions,
    ledger,
    link_decision,
    long_chat_kind,
    next_frame,
    outing_counts,
    paired,
    topic_counts,
    trial_metrics,
)


def test_partial_never_overwrites_final_or_reads_locked_world(tmp_path):
    from scripts.town_study import audit

    trial = tmp_path / "offline-11"
    trial.mkdir()
    (trial / "active.lock").touch()
    (tmp_path / "report.json").write_text("previous")
    with pytest.raises(ValueError, match="AI_PARTIAL"):
        audit(tmp_path)
    result = audit(tmp_path, partial=True)
    assert result["excluded_locked"] == ["offline-11"] and not result["calls"]
    assert (tmp_path / "report.json").read_text() == "previous"
    assert (tmp_path / "partial/report.json").exists()


def test_missing_pool_cannot_be_treated_as_offline(tmp_path):
    from scripts.town_study import read_pool

    assert read_pool(tmp_path) == (0, 0, {})
    (tmp_path / "after-11").mkdir()
    (tmp_path / "after-11/budget.jsonl").touch()
    with pytest.raises(ValueError, match="Missing shared budget"):
        read_pool(tmp_path)


def test_pairing_uses_each_world_once_and_discloses_missing_opportunities():
    rows = [
        (11, dict(y=0, n=1), dict(y=1, n=1)),
        (23, dict(y=100, n=100), dict(y=100, n=100)),
        (37, dict(y=0, n=0), dict(y=1, n=1)),
        (53, None, dict(y=1, n=1)),
    ]
    r = paired(rows, "y", "n")
    assert r["n"] == 2 and r["omitted"] == [37, 53]
    assert r["higher"] == 1 and r["ties"] == 1 and r["lower"] == 0
    assert r["mean"] == 50 and r["ci95"] == [0, 100] and r["sign_p"] == 1
    assert paired([(11, None, None)], "missing") == {"n": 0, "omitted": [11]}


def test_audit_displays_only_paired_worlds_and_distinguishes_percentage_points():
    from scripts.town_audit import paired as audit_pairs

    left, right = dict(y=1, n=4), dict(y=2, n=4)
    missing = dict(y=0, n=0)
    pairs = [(11, left, right), (23, left, missing)]
    group = {"after_minus_before": {"y/n": paired(pairs, "y", "n"), "y": paired(pairs, "y")}}
    table = {"before-11": left, "after-11": right, "before-23": left, "after-23": missing}
    title, rate, count = audit_pairs(group, [11, 23], table)
    assert title == "before -> after"
    assert "n= 1" in rate and "25.00%" in rate and "50.00%" in rate and "(+25.00 pp)" in rate
    assert "n= 2" in count and "(+0.00)" in count


def test_long_chat_separates_an_answer_from_an_actual_return_turn():
    a, b = (0, "a", "b", "first"), (0, "b", "a", "reply")
    assert long_chat_kind([a, b, a]) == "alternating"
    assert long_chat_kind([b, b, a, a, b]) == "alternating"
    assert long_chat_kind([a, b, b]) == "single_switch"
    assert long_chat_kind([a, a, b]) == "single_switch"
    assert long_chat_kind([a, b, (0, "b", "c", "other")]) == "multiparty"
    assert long_chat_kind([a, b, (0, "a", None, "unknown")]) == "unaddressed"


def test_only_preceding_day_dialogues_can_support_a_followup():
    dialogs = {
        "a": [(0, "p", "q", "想喝咖啡吗？"), (0, "q", "p", "好啊。")],
        "b": [(1, "q", "p", "昨天说到咖啡，你喜欢哪种？"), (1, "p", "q", "我想喝拿铁。")],
        "c": [(1, "q", "p", "昨天说到咖啡。")],
        "d": [(2, "p", "q", "昨天说到咖啡。")],
        "e": [(0, "p", "r", "一起去广场吧。")],
        "f": [(1, "r", "p", "昨天说到广场。")],
        "g": [(1, "r", "p", "昨天聊过咖啡。")],
        "h": [(0, "x", "z", "海边"), (1, "z", "x", "好")],
        "i": [(2, "x", "z", "昨天聊过海边。")],
        "j": [(0, "a", "b", "喷泉"), (0, "b", "a", "好"), (0, "c", "b", "也好")],
        "k": [(1, "b", "a", "昨天聊过喷泉。")],
    }
    assert topic_counts(dialogs) == dict(continued=1, replied=1)


def test_cafe_observation_separates_absent_workers_visitors_and_stockout_from_sales():
    cafe = CafeHours({"businesses": [dict(closing_hour=21)]})
    shop = dict(id="shop", location_id="cafe", served=0, stock=5, closing_hour=22)
    town = dict(
        businesses=[shop],
        contracts=[dict(kind="employment", from_id="shop", to_id="a", status="active")],
        issues=[dict(status="passed"), dict(id="review", status="rejected")],
    )
    frame = dict(town_society=town, agents=[], recent_events=[], tick=0)
    frame["recent_events"] = [
        dict(
            tick_no=0,
            event_type="town_issue",
            actor_agent_id="a",
            payload=dict(issue_id=key, action=action, source="llm"),
        )
        for key, action in (("original", "ballot"), ("review", "propose"), ("review", "ballot"))
    ]
    cafe.observe(frame, datetime(2026, 1, 1, 20, 55))
    for day in (1, 2, 3):
        for minute in range(0, 60, 5):
            frame["tick"] += 1
            frame["agents"] = [dict(id="a", current_location_id="cafe", movement=None)]
            if day == 2 and minute == 0:
                frame["recent_events"] = [
                    dict(
                        tick_no=frame["tick"],
                        event_type="listen",
                        actor_agent_id="a",
                        location_id="cafe",
                    )
                ]
            if day == 2 and minute == 5:
                frame["recent_events"] = [
                    dict(
                        tick_no=frame["tick"],
                        event_type="work",
                        actor_agent_id="a",
                        location_id="cafe",
                    )
                ]
                frame["recent_events"].append(dict(frame["recent_events"][0], event_type="listen"))
                frame["agents"].append(dict(id="b", current_location_id="cafe", movement=None))
                town["businesses"] = [dict(shop, served=1, stock=0)]
            if day == 3 and minute == 15:
                break
            cafe.observe(frame, datetime(2026, 1, day, 21, minute))
    assert cafe.summary(town) == dict(
        extended=1,
        late_windows=2,
        late_staffed_slots=1,
        late_listening_slots=1,
        late_full_shifts=0,
        late_unstaffed=1,
        late_no_visitors=1,
        late_stockout=1,
        late_sales=1,
        reviews=1,
        shortened=0,
        reviews_rejected=1,
        model_motions=1,
        model_review_votes=1,
        closing_hour=22,
    )


def test_independent_five_day_world_has_public_metrics_without_entering_paired_samples(
    tmp_path, monkeypatch
):
    from scripts import town_study

    trial = tmp_path / "offline-307"
    folder = trial / "isolated" / "offline-1440-seed307"
    folder.mkdir(parents=True)
    (folder / "0000.json").write_text("{}")
    result = dict(
        seed=307,
        tick=1440,
        mode="offline",
        focus_hint=False,
        elapsed_s=100,
        usage={"requests": 0},
        memories=[],
        action_outcomes={},
    )
    folder.with_suffix(".json").write_text(json.dumps(result))
    monkeypatch.setattr(town_study, "household_roster", lambda _: {})
    monkeypatch.setattr(town_study, "public_counts", lambda *_: dict(frames=1021, reunited=7))
    row = trial_metrics(trial, dict(calls=0, accepted=0, skipped=0, valid_nights=0), {})
    assert row["reunited"] == 7 and row["sample"] == "separate" and not row["included"]
    report = town_study.audit(tmp_path)
    assert report["model"] == "offline" and report["calls"] == 0
    assert report["separate"] == ["offline-307"]


def test_audit_rejects_impossible_contact_and_vote_results():
    from app.experiments.contacts import Contacts
    from scripts.town_audit import check_continuity

    tracker = Contacts()
    town = dict(issues=[], businesses=[dict(closing_hour=21)])
    row = dict(
        trial="offline-307",
        sample="separate",
        **tracker.summary(),
        **tracker.summary("outside_"),
        **tracker.interruptions(),
        **tracker.interruptions("outside_"),
        **tracker.continuity(datetime(2026, 1, 6).date(), set()),
        **CafeHours(town).summary(town),
    )
    assert "offline-307" in check_continuity(row)
    assert "关键词" in check_continuity(dict(row, sample="primary", retained=24000))
    legacy = {k: v for k, v in row.items() if not k.startswith("keyword_")}
    legacy["retained"] = legacy.pop("reviews_rejected")
    assert "offline-307" in check_continuity(legacy)
    for key in (
        "reunited",
        "keyword_replies",
        "reviews_rejected",
        "model_review_votes",
        "ordinary_pairs",
        "outside_left_before_reply",
        "reviews",
        "late_stockout",
        "late_staffed_slots",
        "late_listening_slots",
        "late_full_shifts",
    ):
        with pytest.raises(ValueError):
            check_continuity(dict(row, **{key: 1}))


def test_cost_per_link_counts_action_requests_only_and_requires_settlement():
    from collections import Counter

    from scripts.town_audit import model_cost

    data = Counter()
    assert model_cost(data) == "离线"
    data.update(calls=4, accepted=3, estimate=1000000, reactor_cost=600000)
    assert "无可用估算" in model_cost(data)
    data["links"] = 2
    assert "$0.000300" in model_cost(data)
    data["retained"] = 24000
    assert "无可用估算" in model_cost(data)


def test_clock_allows_delayed_sleep_but_no_gaps_in_waking_hours():
    end = datetime(2026, 3, 3, 6, tzinfo=UTC)
    assert next_frame(end - timedelta(minutes=425), end)
    assert next_frame(end - timedelta(minutes=405), end)
    assert not next_frame(end - timedelta(minutes=430), end)
    assert not next_frame(end - timedelta(minutes=425), end + timedelta(minutes=5))
    assert not next_frame(end, end + timedelta(minutes=10))


def test_public_event_can_only_link_once_to_correct_tick_resident_and_accepted_action():
    event = dict(id="x", event_type="move")
    approvals = {(5, "a", "move"): 88}
    with pytest.raises(ValueError, match="Wrong event"):
        link_decision("wording", event, 5, "a", approvals)
    with pytest.raises(ValueError, match="No accepted"):
        link_decision("visit", event, 5, "b", approvals)
    assert link_decision("visit", event, 5, "a", approvals) == 88
    with pytest.raises(ValueError, match="No accepted"):
        link_decision("walk", event, 5, "a", approvals)


def test_planned_rest_never_overwrites_a_model_action_receipt():
    from scripts.town_study import focus

    sample = dict(
        action_outcomes={},
        usage={"changes": {"rest": 1}},
        receipts={"rest": dict(chosen=1, observed=1)},
        memories=[
            dict(
                type="daily_plan",
                tier="core",
                focus={"rest": dict(plans=3, scheduled=3, observed=3)},
            )
        ],
    )
    row = decisions(sample) | focus(sample)
    assert row["rest_observed"] == 1
    assert row["focus_rest_observed"] == 3


def test_action_receipts_cannot_claim_extra_completions_or_lost_choices():
    action = dict(chosen=1, observed=1, completed=1)
    sample = dict(
        action_outcomes={"observed": 1},
        receipts={"visit": action},
        usage={"changes": {"visit": 1}, "overrides": {"rest->move": 1, "talk->talk": 2}},
    )
    assert decisions(sample)["visit_pending"] == 0
    assert decisions(sample)["action_changed"] == 1
    action["completed"] = 2
    with pytest.raises(ValueError, match="Duplicate"):
        decisions(sample)
    action["completed"] = 1
    sample["usage"] = {}
    with pytest.raises(ValueError, match="differ"):
        decisions(sample)


def test_outing_requires_a_reply_and_both_partners_present_during_the_due_window():
    def speech(key, tick, a, b, message, onsite=True):
        return dict(
            id=key,
            tick_no=tick,
            actor_agent_id=a,
            target_agent_id=b,
            onsite=onsite,
            payload=dict(outing_id="root", message=message),
        )

    start = datetime(2026, 3, 2, 6, tzinfo=UTC)
    end = start + timedelta(hours=30)
    rows = [
        speech("root", 160, "a", "b", TOMORROW),
        speech("reply", 161, "b", "a", CONFIRM),
        speech("too_early", 170, "a", "b", REUNION),
        speech("wrong_pair", 290, "a", "c", REUNION),
        speech("remote", 291, "a", "b", REUNION, False),
    ]
    assert outing_counts(rows, start, end - timedelta(minutes=5)) == dict(confirmed=1, due=0, met=0)
    assert outing_counts(rows, start, end) == dict(confirmed=1, due=1, met=0)
    rows.append(speech("met", 292, "b", "a", REUNION))
    assert outing_counts(rows, start, end) == dict(confirmed=1, due=1, met=1)


def test_recover_public_frames_without_inventing_missing_decisions(tmp_path, monkeypatch):
    from scripts import town_study

    trial = tmp_path / "after-37"
    folder = trial / "isolated" / "hybrid-1440-seed37"
    folder.mkdir(parents=True)
    (folder / "1440.json").touch()
    monkeypatch.setattr(town_study, "summarize", lambda _: {"tick": 1440})
    monkeypatch.setattr(town_study, "public_counts", lambda *_: {"frames": 1021, "speech": 222})
    row = trial_metrics(trial, {"calls": 90}, {})
    assert row["sample"] == "frames_only" and not row["included"]
    assert row["speech"] == 222 and row["calls"] == 90
    assert "plans" not in row and "action_changed" not in row


def test_unfinished_and_contaminated_trials_are_not_used_as_controls(tmp_path):
    trial = tmp_path / "blind-211"
    folder = trial / "isolated"
    folder.mkdir(parents=True)
    metrics = dict(calls=1, accepted=1, skipped=0, valid_nights=0, reactor_accepted=0)
    assert not trial_metrics(trial, metrics, {})["included"]
    sample = dict(
        mode="hybrid",
        seed=211,
        focus_hint=False,
        tick=312,
        elapsed_s=1,
        usage=dict(requests=1, accepted=1),
        action_outcomes={},
        memories=[],
    )
    result = folder / "hybrid.json"
    result.write_text(json.dumps(sample))
    row = trial_metrics(trial, metrics, {})
    assert row["sample"] == "replication" and not row["included"]
    sample["focus_hint"] = True
    result.write_text(json.dumps(sample))
    with pytest.raises(ValueError, match="focus condition"):
        trial_metrics(trial, metrics, {})
    sample.update(focus_hint=False, tick=1440)
    sample["usage"].update(prior_focus_scheduled=0, prior_reflections_used=1)
    result.write_text(json.dumps(sample))
    with pytest.raises(ValueError, match="Schedule mismatch"):
        trial_metrics(trial, metrics, {})


def test_response_receipts_reconcile_every_reservation_and_exclude_private_fields(tmp_path):
    start = dict(
        request=1,
        topic="planner",
        tick=0,
        model=MODEL,
        reserved=12000,
        utc="2026-12-29T15:30:00+00:00",
    )
    answer = dict(
        request=1,
        topic="planner",
        tick=0,
        status=200,
        accepted=False,
        output=2,
        input=4,
        cached=0,
        written=0,
        peak=3600,
        estimate=1800,
        response_hash="a" * 64,
        choice="must not be exported",
    )
    raw = [start, dict(start, request=2), answer, dict(start, request=3)]
    (tmp_path / "budget.jsonl").write_text("\n".join(json.dumps(x) for x in raw))
    target = StringIO()
    entries = {1: (12000, 3600), 2: (12000, None), 3: (12000, None)}
    bad = dict(entries)
    bad[1] = (12000, 3500)
    with pytest.raises(ValueError, match="Unreconciled"):
        ledger(tmp_path, bad, set(), csv.writer(StringIO()))
    row = ledger(tmp_path, entries, set(), csv.writer(target))
    assert not entries
    assert row["calls"] == 3 and row["metered"] == 1 and row["accepted"] == 0
    assert row["retained"] == 24000 and row["estimate"] == 1800
    assert "must not be exported" not in target.getvalue()
