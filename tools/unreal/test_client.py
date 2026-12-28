import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import client
import stage_client
import preview


class ClientTest(unittest.TestCase):
    @patch("preview.ctypes.windll", create=True)
    def test_first_launch_uses_high_only_when_it_fits(self, win):
        win.kernel32.GlobalMemoryStatusEx.return_value = 0
        win.user32.GetSystemMetrics.side_effect = [1920, 1080, 1366]
        self.assertEqual(preview.preset(), "221")
        self.assertEqual(preview.preset(), "011")

    def test_native_menu_settings_are_bounded(self):
        self.assertEqual(
            preview.display("011"),
            ["--resolution", "1280x720", "--quality", "medium", "--fps", "60"],
        )
        self.assertIn("epic", preview.display("230"))
        self.assertIn("2560x1440", preview.display("320"))
        for text in ("", "410", "241", "012", "011 -extra"):
            with self.assertRaises(ValueError):
                preview.display(text)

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
            files = {
                p.name: client.checksum(p)
                for p in source.iterdir()
                if p.is_file() and not p.name.startswith(".")
            }
            (source / client.RELEASE).write_text(
                json.dumps({"version": client.version(files), "files": files})
            )
            (source / "bridge.json").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "bridge.json"):
                client.install(source, programs, menu)
            self.assertFalse(target.exists())
            (source / "bridge.json").write_bytes(b"")
            client.install(source, programs, menu)
            self.assertEqual(client.verify(target), files)
            self.assertTrue((target / "Launch.cmd").is_file())
            self.assertIn("Launch.cmd", (menu / "Truman World.cmd").read_text())
            for name in (".env", "TrumanWorldUE/debug.pdb", "TrumanWorldUE/Saved"):
                self.assertFalse((target / name).exists())
            with self.assertRaises(FileExistsError):
                client.install(source, programs, menu)

    def test_preview_exposes_only_one_executable(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "Windows"
            root.mkdir()
            (root / "Launch.cmd").write_bytes(b"demo")
            for name in (
                "Client/tools/unreal/preview.py",
                "TrumanWorldUE/Binaries/Win64/TrumanWorldUE-Win64-Shipping.exe",
            ):
                path = root / name
                path.parent.mkdir(parents=True)
                path.write_bytes(b"sample")
            files = {
                p.relative_to(root).as_posix(): client.checksum(p)
                for p in root.rglob("*")
                if p.is_file()
            }
            (root / client.RELEASE).write_text(
                json.dumps({"version": client.version(files), "files": files})
            )

            def compile_entry(args, check):
                self.assertTrue(check)
                Path(
                    next(a[5:] for a in args if str(a).startswith("/out:"))
                ).write_bytes(b"MZlauncher")

            with (
                patch("stage_client.stage_client"),
                patch("stage_client.demo.is_shipping", return_value=True),
                patch("stage_client.subprocess.run", side_effect=compile_entry),
                patch.dict("os.environ", SystemRoot=folder),
            ):
                archive = stage_client.portable(root)
            with zipfile.ZipFile(archive) as z:
                self.assertEqual(z.read("TrumanWorld/TrumanWorld.exe"), b"MZlauncher")
                self.assertEqual(z.read("TrumanWorld/Runtime/Launch.cmd"), b"demo")
                self.assertNotIn("TrumanWorld/Launch.cmd", z.namelist())
            stage_client.verify_preview(archive)
            archive.with_suffix(".zip.sha256").write_text("invalid")
            with self.assertRaisesRegex(ValueError, "SHA256"):
                stage_client.verify_preview(archive)

    def test_portable_contains_only_staged_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "Windows"
            root.mkdir()
            (root / "Launch.cmd").write_bytes(b"demo")
            (root / ".env").write_bytes(b"private")
            files = {"Launch.cmd": client.checksum(root / "Launch.cmd")}
            (root / client.RELEASE).write_text(
                json.dumps({"version": client.version(files), "files": files})
            )
            with patch("stage_client.stage_client"):
                archive = stage_client.portable(root)
            with zipfile.ZipFile(archive) as z:
                self.assertEqual(
                    z.namelist(), ["TrumanWorld/Launch.cmd", "TrumanWorld/Release.json"]
                )
            self.assertEqual(
                archive.with_suffix(".zip.sha256").read_text().split()[0],
                client.checksum(archive),
            )

    def test_manifest_cannot_install_outside_staging_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "Launch.cmd").touch()
            files = {
                "Launch.cmd": client.checksum(root / "Launch.cmd"),
                "../outside": "",
            }
            (root / client.RELEASE).write_text(
                json.dumps({"version": client.version(files), "files": files})
            )
            with self.assertRaisesRegex(ValueError, "outside"):
                client.verify(root)
