import unittest
from unittest.mock import patch
import hud_video


class HudVideoTest(unittest.TestCase):
    def test_only_distinct_automation_runs_can_be_joined(self):
        key = "20261227T133118-516344Z"
        for other in (key, "", "../outside", "20261227"):
            with self.assertRaises(ValueError):
                hud_video.join(key, other)

    @patch("hud_video.os.environ", {"TW_FFMPEG": "missing-file.exe"})
    def test_invalid_override_is_not_silently_replaced(self):
        with self.assertRaisesRegex(RuntimeError, "TW_FFMPEG"):
            hud_video.encoder()
