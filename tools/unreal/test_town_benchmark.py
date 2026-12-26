import tempfile
import unittest
from pathlib import Path

from PIL import Image

from town_benchmark import check_water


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
