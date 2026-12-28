import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import package_demo as demo
import ue


class DemoTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.package = self.root / "Windows"
        exe = self.package / "TrumanWorldUE/Binaries/Win64/TrumanWorldUE.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        self.enterContext(patch.object(ue, "RUN", None))
        self.enterContext(patch.object(ue, "CURRENT", ""))
        self.enterContext(
            patch.dict(os.environ, LOCALAPPDATA=str(self.root / "user data"),
                       TRUMANWORLD_UE_USER_DIR="")
        )
        self.enterContext(patch.object(ue, "__file__", str(self.root / "tools/unreal/ue.py")))
        self.execute = self.enterContext(patch.object(ue, "execute"))
        self.execute.return_value = {"warnings": 0, "routes_ok": True}

    def test_development_and_installed_paths(self):
        self.assertEqual(demo.user_dir(), self.root / "user data/TrumanWorldUE")
        self.assertIsNone(ue.process_env())
        project = self.root / "unreal/TrumanWorldUE/TrumanWorldUE.uproject"
        project.parent.mkdir(parents=True)
        project.touch()
        expected = self.root / "build/automation/TrumanWorldUE"
        self.assertEqual(demo.user_dir(), expected)
        self.assertEqual(Path(ue.process_env()["TEMP"]), self.root / "build/temp")
        with patch.dict(os.environ, {"UE-ZenDataPath": "shared-zen"}):
            zen = [v for k, v in ue.process_env().items() if k.lower() == "ue-zendatapath"]
            self.assertEqual(zen, ["shared-zen"])
        packaged = self.root / "dist/UE-Demo/Windows/Client/tools/unreal/ue.py"
        with patch.object(ue, "__file__", str(packaged)):
            self.assertEqual(demo.user_dir(), expected)
        with patch.dict(os.environ, TRUMANWORLD_UE_USER_DIR=str(self.root / "override")):
            self.assertEqual(demo.user_dir(), self.root / "override")

    def run_cli(self, *args):
        with patch.object(sys, "argv", ["package_demo.py", *args]):
            demo.main()

    def test_preview_user_dir_is_scoped_to_checkout(self):
        project = self.root / "unreal/TrumanWorldUE/TrumanWorldUE.uproject"
        project.parent.mkdir(parents=True)
        project.touch()
        packaged = self.root / "dist/UE-Preview/Windows/Client/tools/unreal/ue.py"
        with patch.object(ue, "__file__", str(packaged)):
            self.assertEqual(demo.user_dir(), self.root / "build/automation/TrumanWorldUE")

    def test_shipping_story_has_no_automated_capture(self):
        import client

        binary = self.package / "TrumanWorldUE/Binaries/Win64/TrumanWorldUE-Win64-Shipping.exe"
        binary.touch()
        (self.package / "scene.json").write_text(json.dumps(dict(items=[{}], roads=[])))
        def finish(*args, **kwargs):
            (ue.RUN / "ready.txt").write_text("snapshot 1 1 60")
            return {}
        self.execute.side_effect = finish
        with patch.object(client, "ROOT", self.package):
            demo.launch(client.options("story", "", ""))
        _, cmd, markers = self.execute.call_args.args
        self.assertEqual(cmd[0], binary)
        self.assertEqual(markers, [])
        self.assertIn("-TWDemoSeconds=600", cmd)
        self.assertIn("-TWDemoExit", cmd)
        self.assertNotIn("-RenderOffscreen", cmd)
        for args in (["--story", "60"], ["--story", "--verify-story"], ["--capture"]):
            with self.assertRaises(ValueError):
                self.run_cli("launch", "--package", str(self.package), *args)
        self.execute.assert_called_once()

    def test_release_uses_matching_archive(self):
        with patch("stage_client.portable") as portable:
            self.run_cli("release")
            portable.assert_called_once_with(demo.ARCHIVE / "Windows")
            self.run_cli("release", "--config", "Shipping")
            portable.assert_called_with(demo.ARCHIVE.parent / "UE-Preview/Windows")

    def test_verified_story_checks_interactions(self):
        (self.package / "scene.json").write_text(json.dumps(dict(items=[{}], roads=[])))
        self.run_cli(
            "launch", "--package", str(self.package), "--story", "60", "--verify-story"
        )
        markers = self.execute.call_args.args[2]
        self.assertEqual(sum(m.startswith("TW_DOOR_WALK") for m in markers), 3)
        self.assertEqual(
            [m.split("=")[-1] for m in markers if m.startswith("TW_CUP")],
            ["reach", "lift", "placed", "returned"],
        )

    def test_story_rejects_live_and_early_capture(self):
        for extra in (
            ["--run-id", "demo"],
            ["--capture"],
            ["--director"],
            ["--story", "0"],
        ):
            with self.assertRaises(SystemExit), patch("sys.stderr"):
                self.run_cli("launch", "--story", "30", *extra)
        self.execute.assert_not_called()

    def test_build_stages_scene_and_native_launcher(self):
        (self.package / "TrumanWorldUE.exe").touch()
        (self.root / "StudioCast").mkdir()
        for file in ["StudioCast/imported.json", "models.json"]:
            (self.root / file).write_text("{}")
        scene = {"street_props": {"reef": "rock"}}
        with (
            patch.object(demo, "ARCHIVE", self.root),
            patch.object(ue, "OUT", self.root),
            patch.object(ue, "engine_root", return_value=self.root),
            patch.object(demo.snapshot, "project", return_value=scene),
            patch.object(demo.subprocess, "run") as uat,
            patch("stage_client.stage_client") as stage,
        ):
            self.run_cli("build")
        self.assertIn("-clientconfig=Development", uat.call_args.args[0])
        self.assertIn("-map=/Engine/Maps/Entry", uat.call_args.args[0])
        self.assertEqual(demo.read(self.package / "scene.json"), scene)
        self.assertTrue((self.package / "StartDemo.cmd").is_file())
        stage.assert_called_once_with(self.package)

    def test_launch_uses_fresh_writable_evidence(self):
        source = self.root / "scene.json"
        source.write_text(json.dumps(dict(items=[{}], roads=[])))
        self.run_cli(
            "launch",
            "--package",
            str(self.package),
            "--scene",
            str(source),
            "--hour",
            "18.5",
            "--director",
        )
        args = self.execute.call_args.args[1]
        self.assertIn("-TWSnapshot", args)
        self.assertEqual(self.execute.call_args.kwargs["cwd"], self.package / "TrumanWorldUE")
        self.assertIn("-TWHour=18.5", args)
        self.assertIn("-TWDirector", args)
        self.assertIn(f"-UserDir={ue.RUN.parents[3]}", args)
        self.assertIn(f"-TWEvidence={ue.RUN.name}", args)
        self.assertEqual(demo.read(ue.RUN / "scene.json"), demo.read(source))

    def test_society_tab_uses_director_without_write_access(self):
        source = self.root / "scene.json"
        source.write_text(json.dumps(dict(items=[{}], roads=[])))
        self.run_cli("launch", "--package", str(self.package), "--scene", str(source),
                     "--society", "issues")
        args = self.execute.call_args.args[1]
        self.assertIn("-TWDirector", args)
        self.assertIn("-TWSociety=1", args)
        self.assertFalse(demo.parse_args(["launch", "--society", "issues"]).allow_control)

    def test_archive_has_no_wall_clock_polling(self):
        (self.package / "bridge.json").write_text("[{},{}]")
        with (
            patch("recording.ArchivePlayback") as archive,
            patch("recording.encode_archive", return_value={}),
            patch("recording.output_check"),
            patch("package_demo.shutil.which", return_value="ffprobe"),
            patch.object(ue, "check_png"),
        ):
            archive.return_value.run = "demo"
            archive.return_value.frame_count = 183
            self.run_cli("launch", "--package", str(self.package), "--archive-frames", "frames",
                         "--record", "out.mp4")
        args = self.execute.call_args.args[1]
        self.assertTrue({"-TWArchiveFrames=183", "-FPS=30", "-UseFixedTimeStep"} <= set(args))
        self.assertIsNone(self.execute.call_args.kwargs["live"])

    def test_live_polls_before_launch(self):
        (self.package / "bridge.json").write_text("[{},{}]")
        with patch.object(demo, "Live") as bridge:
            bridge.return_value.run = "demo"
            self.run_cli(
                "launch",
                "--package",
                str(self.package),
                "--run-id",
                "demo",
                "--view",
                "Cafe",
            )
        bridge.return_value.connect.assert_called_once_with()
        self.assertIn("-TWLive", self.execute.call_args.args[1])
        self.assertIn("-TWTownView=Cafe", self.execute.call_args.args[1])
        self.assertNotIn("-TWSnapshot", self.execute.call_args.args[1])
        self.assertIs(self.execute.call_args.kwargs["live"], bridge.return_value)
        self.assertEqual(self.execute.call_args.kwargs["context"]["simulation_run_id"], "demo")
        self.assertTrue(self.events()[-1]["routes_ok"])

    def test_control_requires_explicit_local_director(self):
        for extra in (
            ["--director"],
            ["--run-id", "demo"],
            ["--run-id", "demo", "--director", "--api", "http://127.0.0.1:80@elsewhere/api"],
            ["--run-id", "demo", "--director", "--api", "https://example.org/api"],
        ):
            with self.assertRaises(SystemExit), patch("sys.stderr"):
                self.run_cli("launch", "--allow-control", *extra)
        self.execute.assert_not_called()

    def test_admin_password_does_not_reach_game_or_unapproved_session(self):
        (self.package / "bridge.json").write_text("[{},{}]")
        args = ("launch", "--package", str(self.package), "--run-id", "demo", "--director")
        self.execute.side_effect = lambda *a, **kw: self.assertNotIn(
            "TRUMANWORLD_DEMO_ADMIN_PASSWORD", os.environ
        ) or {}
        with patch.object(demo, "Live") as bridge, patch.object(demo, "Workbench") as controls, patch.dict(
            os.environ, TRUMANWORLD_DEMO_ADMIN_PASSWORD="secret", TRUMANWORLD_VERIFY_WORKBENCH="2",
        ):
            bridge.return_value.run = "demo"
            self.run_cli(*args)
            controls.assert_not_called()
            self.run_cli(*args, "--allow-control")
            self.assertEqual(controls.call_args.args[1], "secret")
            self.assertNotIn("-TWControlCheck", self.execute.call_args.args[1])
            self.assertEqual(os.environ["TRUMANWORLD_DEMO_ADMIN_PASSWORD"], "secret")

    def test_isolated_time_control_check_requires_both_markers(self):
        (self.package / "bridge.json").write_text("[{},{}]")
        with patch.object(demo, "Live") as bridge, patch.object(demo, "Workbench"), patch.dict(
            os.environ, TRUMANWORLD_DEMO_RUN="http://127.0.0.1:18080/api/runs/demo",
            TRUMANWORLD_VERIFY_WORKBENCH="2",
        ):
            bridge.return_value.run = "demo"
            self.run_cli("launch", "--package", str(self.package), "--run-id", "demo", "--director")
            self.assertIn("-TWControlCheck", self.execute.call_args.args[1])
            self.assertIn("TW_WORKBENCH_CHECK_OK", self.execute.call_args.args[2])
            self.assertIn("TW_CONTROL_CHECK_OK", self.execute.call_args.args[2])

    def events(self):
        return [json.loads(row) for row in (ue.RUN / "events.jsonl").read_text(encoding="utf-8").splitlines()]

    def test_cutaway_uses_fixed_camera(self):
        (self.package / "scene.json").write_text(json.dumps(dict(items=[{}], roads=[])))
        args = ["launch", "--package", str(self.package), "--view", "Cafe"]
        self.run_cli(*args)
        self.assertIn("-TWTownView=Cafe", self.execute.call_args.args[1])
        with self.assertRaises(SystemExit), patch("sys.stderr"):
            self.run_cli(*args, "--director")

    def test_rejects_empty_scene_before_launch(self):
        (self.package / "scene.json").write_text('{"items":[],"roads":[]}')
        with self.assertRaisesRegex(ValueError, "projected scene"):
            self.run_cli("launch", "--package", str(self.package))
        self.execute.assert_not_called()
        self.assertEqual(self.events()[-2]["error_type"], "ValueError")
        self.assertFalse(self.events()[-1]["ok"])
