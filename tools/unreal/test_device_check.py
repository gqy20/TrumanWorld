import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import device_check as device

LOG = """
LogD3D12RHI: Found D3D12 adapter 0: NVIDIA
LogD3D12RHI: Driver Version: 621.14
LogD3D12RHI: Chosen D3D12 Adapter Id = 1
LogD3D12RHI: Display: Creating D3D12 RHI with Max Feature Level SM5
LogRHI: RHI Adapter Info:
LogRHI:             Name: Intel(R) Arc(TM) Graphics
LogRHI:   Driver Version: 32.0.101.8243 (internal:32.0.101.8243, unified:101.8243)
"""


class DeviceCheckTest(unittest.TestCase):
    def test_requires_actual_selected_hardware(self):
        report = device.hardware(LOG, None)
        self.assertEqual(report["gpu"], "Intel(R) Arc(TM) Graphics")
        self.assertEqual(report["driver"], "32.0.101.8243")
        for log in (
            LOG.replace("Id = 1", "Id = 0"),
            LOG.replace("Intel(R) Arc(TM) Graphics", "Microsoft Basic Render Driver"),
            LOG.split("LogRHI:")[0],
        ):
            with self.subTest(log=log), self.assertRaises(ValueError):
                device.hardware(log, 1)

    def test_missing_morphs_or_mismatched_resolution_fail_the_run(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "director.log").write_text(LOG)
        skins = [dict(lods=4, morphs=6) for _ in range(6)]
        with (
            patch.object(device.client, "verify", return_value={}),
            patch.object(device.bench, "measure", return_value=dict(skins=skins)),
        ):
            image = root / "baseline.png"
            image.write_bytes(bytes(16) + struct.pack(">II", 1920, 1080))
            report = device.check(root, root, root, 1)
            self.assertEqual(report["sha256"], device.client.checksum(image))
            image.write_bytes(bytes(16) + struct.pack(">II", 2560, 1440))
            self.assertEqual(device.check(root, root, root, 1, "2560x1440")["resolution"], "2560x1440")
            image.write_bytes(bytes(16) + struct.pack(">II", 1280, 720))
            with self.assertRaisesRegex(ValueError, "1920x1080"):
                device.check(root, root, root, 1)
            skins[3]["morphs"] = 0
            with self.assertRaisesRegex(ValueError, "morph"):
                device.check(root, root, root, 1)

    def test_shipping_verifies_actual_gpu_size_and_full_sample(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "gpu.txt").write_text("D3D12\nGPU A\n555.0\n2560x1440")
        csv = root / "baseline.csv"
        csv.write_text("frame,ms\n" + "".join(f"{i},20\n" for i in range(360)))
        self.assertEqual(device.shipping_metrics(root, "2560x1440", "GPU A")["fps"], 50)
        for size, gpu in [("1920x1080", "GPU A"), ("2560x1440", "GPU B")]:
            with self.assertRaises(ValueError):
                device.shipping_metrics(root, size, gpu)
        csv.write_text("frame,ms\n0,20\n")
        with self.assertRaises(ValueError):
            device.shipping_metrics(root, "2560x1440", "GPU A")

    def test_shipping_rejects_wrong_quality_or_limit(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "scene.json").write_text("{}")
        with (
            patch.object(device.client, "verify", return_value={}),
            patch.object(device.package_demo, "is_shipping", return_value=True),
            patch.object(device.package_demo, "check_ready", return_value=(1, 1, 60)),
            patch("ue.execute") as execute,
            patch("ue.RUN", None),
            patch("ue.CURRENT", None),
        ):
            with self.assertRaisesRegex(ValueError, "frame cap"):
                device.check(root, root, root / "run", None, "2560x1440", quality="medium")
            self.assertIn("-TWMaxFPS=30", execute.call_args.args[1])
            self.assertIn("-TWQuality=1", execute.call_args.args[1])

    def test_integrity_failure_preserves_report_and_does_not_launch(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with (
            patch.object(device.package_demo, "user_dir", return_value=root),
            patch.object(device.bench, "measure") as measure,
            patch.object(sys, "argv", ["check", "--package", str(root)]),
            patch.dict(device.os.environ, {}),
            patch("builtins.print"),
            self.assertRaises(SystemExit) as failure,
        ):
            device.main()
        self.assertEqual(failure.exception.code, 1)
        measure.assert_not_called()
        data = json.loads(next(root.rglob("device.json")).read_text())
        self.assertFalse(data["ok"])
        self.assertIn("Release.json", data["error"])
