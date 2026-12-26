import tempfile
import unittest
from pathlib import Path

from PIL import Image

from town_benchmark import check_water, populate


class PopulationTest(unittest.TestCase):
    def test_reuses_cast_and_skips_duplicate_roads(self):
        actor = dict(kind="agent", id="a", position=[0, 0, 0], offset=0, mesh="Alice")
        road = dict(start=[0, 0, 0], end=[432, 0, 0])
        scene = dict(items=[actor], roads=[road, road])
        populate(scene, 7)
        self.assertEqual(len({a["id"] for a in scene["items"]}), 7)
        self.assertEqual(len({tuple(a["position"]) for a in scene["items"]}), 7)
        self.assertTrue(all(a["mesh"] == "Alice" for a in scene["items"]))
        with self.assertRaisesRegex(ValueError, "insufficient"):
            populate(scene, 8)


class WaterTest(unittest.TestCase):
    def test_isolates_bad_sea_in_otherwise_coloured_frame(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "frame.png"
            frame = Image.new("RGB", (320, 180), (45, 180, 205))
            frame.save(path)
            check_water(path)
            for shade in ("black", "grey"):
                frame.paste(shade, (280, 130, 320, 180))
                frame.save(path)
                with self.assertRaisesRegex(ValueError, "sea material"):
                    check_water(path)
