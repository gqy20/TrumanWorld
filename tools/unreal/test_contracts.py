"""Check public fixtures through the read-only bridge without launching UE."""

import json
from pathlib import Path
from unittest.mock import patch

import yaml
from jsonschema import Draft202012Validator

import live
import test_live
import ue

ROOT = Path(__file__).resolve().parents[2] / "contracts"


def fixture(name):
    return json.loads((ROOT / "fixtures" / f"{name}.json").read_text(encoding="utf-8"))


class ContractTest(test_live.LiveFixture):
    def setUp(self):
        super().setUp()
        self.data.update(fixture("normal"))
        self.assertEqual(self.data["run"]["id"], self.bridge.run)

    def test_actions(self):
        table = yaml.safe_load((ROOT / "actions/actions.yml").read_text(encoding="utf-8"))
        self.assertEqual(table, {"version": 1, "aliases": live.ACTIVITY_CLIPS})

    def test_interaction_then_release(self):
        for character in self.bridge.assets[2].values():
            character["clips"].update(sit="seat", drink="cup")
        self.bridge.assets.append({"cup": "mesh"})
        self.data["private_memory"] = "not-for-rendering"
        for name in ("interaction", "interrupted"):
            case = fixture(name)
            agent = next(a for a in self.data["agents"] if a["id"] == case["agent_id"])
            agent["activity"] = case["activity"]
            self.data["object_states"] = case["object_states"]
            self.data["tick"] += 1
            frame = self.poll()
            self.assertNotIn("not-for-rendering", json.dumps(frame))
            row = next(i for i in frame["items"] if i["id"] == agent["id"])
            for key, value in case["expected"].items():
                self.assertEqual(row[key], value, (name, key))

    def test_reconnect_and_log_context(self):
        schema = json.loads((ROOT / "observability/event.schema.json").read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
        self.bridge.event = ue.event
        with patch.object(ue, "RUN", self.folder):
            for case in fixture("disconnected"):
                self.response.status = case["http"]
                self.assertEqual(self.poll() is not None, case["published"])
                self.assertEqual((self.folder / "stale").exists(), case["stale"])
        lines = (self.folder / "events.jsonl").read_text(encoding="utf-8").splitlines()
        events = [json.loads(line) for line in lines]
        for event in events:
            validator.validate(event)
            self.assertEqual(event["simulation_run_id"], self.bridge.run)
        acks = [e for e in events if e["event"] == "live.acknowledged"]
        self.assertEqual([e["recovered"] for e in acks], [False, True])
        published = [e["request_id"] for e in events if e["event"] == "live.published"]
        self.assertEqual(published, [e["request_id"] for e in acks])
        self.assertFalse(validator.is_valid({k: v for k, v in acks[0].items() if k != "request_id"}))
