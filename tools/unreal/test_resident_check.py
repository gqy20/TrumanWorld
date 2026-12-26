import unittest

from resident_check import verify_residents


def frames():
    for tick in (0, 1):
        context = dict(
            simulation_run_id="town",
            automation_run_id="run",
            tick=tick,
            request_id=str(tick),
        )
        agents = {
            str(i): dict(intent="work", interaction_id=f"act-{i}", location_id="office")
            for i in range(6)
        }
        yield dict(
            context,
            event="live.published",
            http_status=200,
            request_id_match=True,
            residents=agents,
        )
        yield dict(context, event="detail", code="TW_LIVE_APPLIED", agents=6)
        if tick == 0:
            for agent, state in agents.items():
                yield dict(
                    context,
                    event="detail",
                    code="TW_STATE_TREE",
                    agent_id=agent,
                    phase="Perform",
                    **state,
                )
                yield dict(
                    context, event="detail", code="TW_MOTION", agent_id=agent
                ) | {"from": "idle", "to": "work"}
        yield dict(context, event="live.acknowledged")
    yield dict(automation_run_id="run", event="run.end", ok=True)


class ResidentCheckTest(unittest.TestCase):
    def test_correct_intent_does_not_excuse_a_blocked_route(self):
        rows = list(frames())
        rows.insert(2, dict(rows[2], code="TW_ROOM_BLOCKED"))
        with self.assertRaisesRegex(ValueError, "Blocked resident"):
            verify_residents(rows)

    def test_unchanged_activity_does_not_need_another_state_enter(self):
        result = verify_residents(frames())
        self.assertEqual(result["matched_actions"], {"work": 6})
        self.assertEqual(result["frames"], 2)

    def test_cross_run_and_mismatched_state_fail(self):
        for field in (
            "intent",
            "location_id",
            "interaction_id",
            "request_id",
            "simulation_run_id",
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                rows = list(frames())
                rows[2][field] = "other"
                verify_residents(rows)

    def test_spawn_pose_alone_is_not_a_motion_transition(self):
        rows = list(frames())
        for row in rows:
            if row.get("code") == "TW_MOTION":
                row["from"] = "None"
        with self.assertRaises(ValueError):
            verify_residents(rows)

    def test_missing_ue_evidence_fails(self):
        for index in (1, 2, 3, -2, -1):
            with self.subTest(index=index), self.assertRaises(ValueError):
                rows = list(frames())
                del rows[index]
                verify_residents(rows)
