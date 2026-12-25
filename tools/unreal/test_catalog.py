import tempfile
import unittest
from pathlib import Path

from catalog import describe, inventory


class CatalogTest(unittest.TestCase):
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
