import json
import tempfile
import unittest
from pathlib import Path

from playtest_report import GOALS, report, summary


class PlaytestReportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.before = dict(
            event="play.view", role="resident", tick=2, turns=1, replied=True
        )
        self.talk = dict(
            event="play.action",
            role="resident",
            action="talk",
            http_status=200,
            message="secret",
        )
        self.after = dict(self.before, tick=3, turns=2)

    def run_folder(self, events, profile="social", notes=(), **fields):
        folder = self.root / str(len(list(self.root.iterdir())))
        folder.mkdir()
        meta = dict(
            run=folder.name,
            profile=profile,
            version="v1",
            status="completed",
            outcome="success",
            duration=15,
        )
        meta.update(fields)
        (folder / "manifest.json").write_text(json.dumps(meta), encoding="utf8")
        for key, rows in (
            ("events", events),
            ("observations", notes),
            ("actions", [dict(step=1, time=2, action="type", text="secret")]),
        ):
            (folder / (key + ".jsonl")).write_text(
                "".join(json.dumps(r) + "\n" for r in rows), encoding="utf8"
            )
        return folder

    def test_social_requires_new_reply_to_accepted_action(self):
        for stream in (
            [self.after],
            [self.before, self.talk, dict(self.after, turns=1)],
            [self.before, self.talk, dict(self.after, role="truman")],
            [self.before, dict(self.talk, http_status=409), self.after],
        ):
            self.assertIn(
                "未核实完成", report(self.run_folder(stream)).read_text(encoding="utf8")
            )
        result = report(
            self.run_folder([self.before, self.talk, self.after])
        ).read_text(encoding="utf8")
        self.assertIn("**核实完成**", result)
        self.assertNotIn("secret", result)

    def test_full_journal_requires_matching_request(self):
        talk = dict(self.talk, request_id="new")
        for key in ("older", "new"):
            stream = [dict(self.before, turns=40), talk, dict(self.after, turns=40, reply_to=key)]
            result = report(self.run_folder(stream)).read_text(encoding="utf8")
            self.assertEqual("**核实完成**" in result, key == "new")

    def test_director_requires_correlated_confirmation(self):
        accepted = dict(
            event="director.receipt",
            status="accepted",
            request_id="a",
            location_id="loc",
            event_type="shutdown",
        )
        observed = dict(accepted, event="director.observed", frame_id="b")
        ack = dict(event="live.acknowledged", request_id="b")
        for obs, expected in (
            (observed, True),
            (dict(observed, location_id="else"), False),
            (dict(observed, request_id="x"), False),
        ):
            out = report(self.run_folder([accepted, obs, ack], "director")).read_text(
                encoding="utf8"
            )
            self.assertEqual("**核实完成**" in out, expected)

    def test_director_power_and_weather(self):
        view = dict(event="play.view", tick=1, role="director", sky="clear")
        event = dict(
            event="play.action", role="director", http_status=200, action="power_outage"
        )
        effect = dict(
            event="detail",
            code="TW_TOWN_POWER",
            tick=2,
            message="TW_TOWN_POWER tick=2 outages=loc",
        )
        for action, end, passed in (
            (event, effect, True),
            (dict(event, request_id="new", location_id="else"), effect, False),
            (event, dict(effect, tick=6), False),
            (
                dict(event, event="play.environment", action="rain"),
                dict(view, sky="rain"),
                True,
            ),
        ):
            out = report(self.run_folder([view, action, end], "director")).read_text(
                encoding="utf8"
            )
            self.assertEqual("**核实完成**" in out, passed)

    def test_entry_needs_discovery(self):
        self.assertEqual(set(GOALS), {"social", "director", "newcomer"})
        events = [self.before, dict(event="live.acknowledged", tick=2)]
        for notes, passed in (
            ([], False),
            ([dict(type="discovery", text="认识了小镇")], True),
        ):
            out = report(self.run_folder(events, "newcomer", notes)).read_text(
                encoding="utf8"
            )
            self.assertEqual("**核实完成**" in out, passed)

    def test_compare_includes_interruptions_and_skips_showcase(self):
        win = [self.before, self.talk, self.after]
        first = self.run_folder(win)
        fail = self.run_folder(
            [],
            notes=[dict(type="blocked", text="找不到入口", time=7, step=3)],
            status="interrupted",
            outcome="timeout",
        )
        with (fail / "events.jsonl").open("a") as f:
            f.write("{")
        text = report(fail).read_text(encoding="utf8")
        self.assertIn("找不到入口", text)
        self.assertIn("证据缺口", text)
        out = summary(
            [
                first,
                fail,
                first,
                self.run_folder(win, mode="showcase"),
                self.run_folder(win, version="v2"),
            ],
            self.root / "batch" / "summary.md",
        )
        text = out.read_text(encoding="utf8")
        self.assertIn("|social|v1|1/2|50.0%|0|1|1|1|", text)
        self.assertIn("|social|v2|1/1|100.0%", text)

    def test_stalled_window_links_last_step(self):
        folder = self.run_folder(
            [],
            notes=[dict(type="attempt", time=i, step=i) for i in range(1, 16)],
            outcome="blocked",
        )
        (folder / "screenshots").mkdir()
        (folder / "screenshots/015.jpg").touch()
        (folder / "actions.jsonl").write_text(
            json.dumps(dict(step=15, screenshot="screenshots/015.jpg")), encoding="utf8"
        )
        text = report(folder).read_text(encoding="utf8")
        self.assertIn("连续 15 步", text)
        self.assertIn("00:15", text)
        self.assertIn("](screenshots/015.jpg)", text)
