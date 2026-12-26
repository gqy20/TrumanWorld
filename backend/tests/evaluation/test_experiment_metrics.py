from types import SimpleNamespace

from app.experiments.metrics import metrics
from tests.factories import make_event


def test_count_visible_pairs_and_omit_unobserved_rates():
    events = [
        make_event(
            str(i),
            run_id="r",
            tick_no=i,
            event_type="speech",
            actor_agent_id=a,
            target_agent_id=b,
            visibility=v,
            payload={"conversation_id": cid},
        )
        for i, (a, b, cid, v) in enumerate(
            [
                ("a", "b", "1", "public"),
                ("b", "a", "1", "public"),
                ("b", "c", "2", "public"),
                ("a", "main", "3", "public"),
                ("a", "c", "4", "private"),
            ]
        )
    ]
    result = metrics(events[::-1], [], "main")
    assert result["conversations"] == result["partner_pairs"] == result["initiators"] == 2
    assert not any(k.endswith("_rate") for k in result)
    assert result["spoken"] == 2 and result["productive_share"] == 0


def test_revisions_and_reciprocal_plans_count_once():
    rows = []
    for a, b in [("alice", "bob"), ("bob", "alice")]:
        for i, state in enumerate(["open", "open", "fulfilled", "open", "fulfilled"]):
            d = dict(
                state=state,
                related_agent_id=b,
                location_id="cafe",
                due="2026-03-02" if i < 3 else "2026-03-03",
            )
            if i == 1:
                d.update(obstacle="location_unavailable", adjustment="relocated")
            rows.append(
                SimpleNamespace(
                    id=f"{a}{i}",
                    previous_id=f"{a}{i - 1}",
                    agent_id=a,
                    tick_no=i,
                    kind="outing",
                    source_event_id=str(i),
                    details=d,
                )
            )
    for i, state in enumerate(["trial", "enabled", "enabled"]):
        rows.append(
            SimpleNamespace(
                id=i, previous_id=i - 1, tick_no=i, kind="skill", details=dict(state=state)
            )
        )
    result = metrics([], rows[::-1], "main")
    assert result["commitments"] == result["fulfilled"] == 2
    assert result["repeated_outings"] == 1
    assert result["obstacles"] == result["replanned"] == result["recovered"] == 1
    assert result["skill_trials"] == result["skill_activations"] == 1
    assert (
        result["fulfillment_rate"]
        == result["recovery_rate"]
        == result["skill_activation_rate"]
        == 1
    )


def test_public_outcome_proxy_deduplicates_reports_and_private_contacts():
    from app.sim.social import WORK_ACCOUNT, TOMORROW, CONFIRM

    events = [
        make_event(
            str(i),
            run_id="r",
            tick_no=i,
            event_type="speech",
            actor_agent_id="a",
            target_agent_id="b",
            visibility="private" if i == 4 else "public",
            payload={"conversation_id": str(i), "message": message},
        )
        for i, message in enumerate([WORK_ACCOUNT, WORK_ACCOUNT, TOMORROW, CONFIRM, TOMORROW])
    ]
    result = metrics(events, [], "main")
    assert result["spoken"] == 4 and result["productive_share"] == 0.25
    assert result["invitations"] == result["accepted"] == 1
