import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from catalog import demo_plan, describe, inventory
from pbr_sample import sample


class CatalogTest(unittest.TestCase):
    def test_demo_inventory_counts_retries_and_imports_only_matched_files(self):
        source = Path(__file__).resolve().parents[2] / "art/tripo/narrative_world/demo"
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "art/tripo/narrative_world/demo"
            folder.mkdir(parents=True)
            (folder / "catalog.json").write_bytes((source / "catalog.json").read_bytes())
            catalog, plan = demo_plan(folder)
            expected = {
                f"{group}{index:02d}"
                for group, count in zip("ABCDEFG", (8, 10, 8, 15, 9, 6, 4))
                for index in range(1, count + 1)
            }
            self.assertEqual(set(catalog["assets"]), expected)
            self.assertEqual((plan["remaining"], plan["estimated_new"]), (3960, 3600))
            data = sample()
            (folder / "A01.glb").write_bytes(data)
            ledger = folder / "studio.json"
            records = {key: dict(task=str(uuid4()), credits=60) for key in ("A01", "A01-r1", "D15")}
            ledger.write_text(json.dumps(records))
            with self.assertRaisesRegex(ValueError, "A01"):
                demo_plan(folder)
            records["A01"]["sha256"] = hashlib.sha256(data).hexdigest()
            ledger.write_text(json.dumps(records))
            self.assertEqual([row["id"] for row in inventory(Path(tmp))], ["demo.A01"])
            _, plan = demo_plan(folder)
            self.assertEqual((plan["spent"], plan["estimated_new"]), (180, 3480))
            records["A01-r1"]["credits"] = 3960
            ledger.write_text(json.dumps(records))
            with self.assertRaisesRegex(ValueError, "budget"):
                demo_plan(folder)

    def test_current_web_models(self):
        rows = inventory(Path(__file__).resolve().parents[2])
        web = {r["id"]: r for r in rows if r["source"] == "web"}
        for key in ("home.row", "cafe.corner", "park.old-oak", "office.midrise", "clinic.corner"):
            self.assertGreater(web[key]["triangles"], 0)

    def test_normalized_folder_collision(self):
        source = Path(__file__).resolve().parents[2] / "frontend/public/world/buildings"
        with tempfile.TemporaryDirectory() as folder:
            web = Path(folder) / "frontend/public/world"
            web.mkdir(parents=True)
            (web / "same-name.glb").write_bytes((source / "home-row.glb").read_bytes())
            (web / "same_name.glb").write_bytes((source / "cafe-corner.glb").read_bytes())
            with self.assertRaisesRegex(ValueError, "目录重名"):
                inventory(Path(folder))

    def test_pointer_is_not_a_mesh(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "missing.glb"
            path.write_bytes(b"version https://git-lfs.github.com/spec/v1\n")
            self.assertEqual(describe(path, "godot")["state"], "lfs_pointer")
            with self.assertRaises(ValueError):
                describe(path, "web")
            path.write_bytes(b"glTF")
            with self.assertRaises(ValueError):
                describe(path, "web")
