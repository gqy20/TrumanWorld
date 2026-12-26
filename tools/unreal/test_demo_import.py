import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from demo_import import import_demo, publish, read


class DemoImportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "unreal/TrumanWorldUE"
        self.out = self.project / "Saved/Automation"
        self.run = self.out / "runs/01"
        self.run.mkdir(parents=True)
        mesh = self.package("a" * 24)
        base = (
            "home.row",
            "office.midrise",
            "park.old-oak",
            "cafe.corner",
            "street.pine",
        )
        publish(self.out / "models.json", dict.fromkeys(base, mesh))
        publish(self.out / "CafeProps.json", {"cup": {"mesh": mesh}})
        self.demo = self.out / "Demo"
        ready = {}
        for name in ("A01", "A02", "A03", "A04", "D01", "G03"):
            for i, sub in enumerate(("", "LOD0", "LOD1", "LOD2")):
                folder = self.demo / name / sub
                folder.mkdir(parents=True)
                data = (name + sub).encode()
                (folder / "candidate.glb").write_bytes(data)
                digest = hashlib.sha256(data).hexdigest()
                publish(folder / "pbr.json", {"sha256": digest, "triangles": 80 >> i})
                if not sub:
                    ready[name] = {"sha256": digest}
        catalog = {"assets": {k: {"lod": [40, 20, 10]} for k in ready}}
        planner = patch(
            "demo_import.demo_plan", return_value=(catalog, {"ready": ready})
        )
        planner.start()
        self.addCleanup(planner.stop)
        self.calls = []

    def package(self, key):
        path = f"Generated/Automation/LOD/Classic_{key}/Level0/candidate"
        asset = self.project / "Content" / f"{path}.uasset"
        asset.parent.mkdir(parents=True, exist_ok=True)
        asset.touch()
        return f"/Game/{path}.candidate"

    def invoke(self, index, keys):
        self.calls.append(keys)
        batch = read(self.run / f"demo-{index}.json")
        for item in batch.values():
            item["mesh"] = self.package(item["hashes"][1][:24])
        publish(self.run / f"demo-{index}-result.json", batch)
        if index == 2:
            raise RuntimeError("crash after save")

    def test_street_flowers_upgrade_old_material_once(self):
        report = self.demo / "ue-lods.json"
        import_demo(self.out, self.run, self.invoke, ["G03"])
        old = read(report)
        self.assertTrue(old["G03"].pop("instanced"))
        publish(report, old)
        for _ in range(2):
            import_demo(self.out, self.run, self.invoke, ["G03"])
        self.assertEqual(self.calls, [["G03"], ["G03"]])

    def test_only_source_can_drop_degenerate_faces(self):
        def trimmed(index, keys):
            self.invoke(index, keys)
            path = self.run / f"demo-{index}-result.json"
            batch = read(path)
            batch[keys[0]]["original"] -= 2
            if keys[0] == "A02":
                batch["A02"]["triangles"][0] -= 1
            publish(path, batch)

        import_demo(self.out, self.run, trimmed, ["A01"])
        with self.assertRaisesRegex(ValueError, "invalid Demo import"):
            import_demo(self.out, self.run, trimmed, ["A02"])

    def test_resumes_unconfirmed_batch_and_preserves_other_models(self):
        with self.assertRaisesRegex(RuntimeError, "crash"):
            import_demo(self.out, self.run, self.invoke)
        self.assertEqual(len(read(self.demo / "ue-lods.json")), 4)
        self.assertNotIn("demo.D01", read(self.out / "models.json"))
        import_demo(self.out, self.run, self.invoke)
        import_demo(self.out, self.run, self.invoke)
        self.assertEqual(self.calls, [["A01", "A02", "A03", "A04"], ["D01", "G03"], ["D01", "G03"]])
        models = read(self.out / "models.json")
        self.assertTrue(
            {"demo.cup", "demo.D01", "demo.A01", "street.pine"} <= models.keys()
        )
        self.assertEqual(len(read(self.demo / "ue-lods.json")), 6)

    def test_selective_import_rejects_missing_or_corrupt_lods(self):
        import_demo(self.out, self.run, self.invoke, ["A01"])
        for names in (["B01"], ["A01", "A01"]):
            with self.assertRaises(ValueError):
                import_demo(self.out, self.run, self.invoke, names)
        (self.demo / "A01/LOD2/candidate.glb").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "stale"):
            import_demo(self.out, self.run, self.invoke, ["A01"])
        self.assertEqual(self.calls, [["A01"]])
