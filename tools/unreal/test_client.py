import tempfile
import unittest
from pathlib import Path

import client


class ClientTest(unittest.TestCase):
    def test_offline_ignores_entered_connection(self):
        story = client.options("story", "unused", "unused")
        self.assertEqual(story.story, 600)
        self.assertIsNone(story.run_id)
        director = client.options("director", "", "")
        self.assertTrue(director.director)
        self.assertIsNone(director.story)

    def test_live_requires_valid_public_endpoint_and_uuid(self):
        run = "be04d5c8-42cf-4811-9e55-e2a72f8cbd28"
        api = "https://localhost:18080/api"
        live = client.options("live", api, run)
        self.assertEqual((live.api, live.run_id, live.director), (api, run, True))
        for invalid in (
            "file:///etc",
            "http://a@b",
            "https://x:99999",
            api + "?secret=1",
            api + "#private",
            "https://some host",
        ):
            with self.assertRaises(ValueError):
                client.options("live", invalid, run)
        with self.assertRaises(ValueError):
            client.options("live", api, "invalid")

    def test_per_user_install_avoids_private_data_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source, programs, menu = root / "package", root / "Programs", root / "menu"
            for name in ("Client", "Engine", "TrumanWorldUE/Saved"):
                (source / name).mkdir(parents=True)
            for name in (
                "StartDemo.cmd",
                "Director.cmd",
                "TrumanWorldUE.exe",
                "Launch.cmd",
                "scene.json",
                ".env",
                "TrumanWorldUE/debug.pdb",
                "TrumanWorldUE/Saved/log",
            ):
                (source / name).touch()
            with self.assertRaises(FileNotFoundError):
                client.install(source, programs, menu)
            target = programs / "TrumanWorld"
            self.assertFalse(target.exists())
            (source / "bridge.json").touch()
            client.install(source, programs, menu)
            self.assertTrue((target / "Launch.cmd").is_file())
            self.assertIn("Launch.cmd", (menu / "Truman World.cmd").read_text())
            for name in (".env", "TrumanWorldUE/debug.pdb", "TrumanWorldUE/Saved"):
                self.assertFalse((target / name).exists())
            with self.assertRaises(FileExistsError):
                client.install(source, programs, menu)
