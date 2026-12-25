import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from PIL import Image

import pbr
import props


def changed(edit):
    data = pbr.sample()
    n = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20 : 20 + n])
    edit(doc)
    chunk = json.dumps(doc).encode()
    chunk += b" " * (-len(chunk) % 4)
    return (
        struct.pack(
            "<4sIII4s", b"glTF", 2, len(data) - n + len(chunk), len(chunk), b"JSON"
        )
        + chunk
        + data[20 + n :]
    )


class PropTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.run = Path(temp.name)
        self.cache = self.run / "cache"
        self.glb = self.run / "local.glb"
        self.glb.write_bytes(pbr.sample())
        self.task = str(uuid4())

    def test_local_batch_checks_receipt_and_duplicate_geometry(self):
        folder = self.run / "source"
        folder.mkdir()
        for name in ("A", "B"):
            (folder / f"{name}.glb").write_bytes(self.glb.read_bytes())
        receipt = {
            "task": self.task,
            "credits": 60,
            "sha256": pbr.prepare(self.glb, self.run)["sha256"],
        }
        ledger = folder / "studio.json"
        ledger.write_text(json.dumps({"A": receipt, "B": receipt}))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            pbr.batch(folder, self.run, "AB")
        rows = pbr.batch(folder, self.run / "A", "A")
        self.assertEqual(rows["A"]["task"], self.task)
        ledger.write_text(json.dumps({"A": dict(receipt, sha256="wrong")}))
        with self.assertRaisesRegex(ValueError, "mismatch"):
            pbr.batch(folder, self.run / "B", "A")

    def test_lod_chain_requires_smaller_meshes_and_same_materials(self):
        row = pbr.validate(self.glb.read_bytes())
        for i in range(3):
            folder = self.run / "cup" / f"LOD{i}"
            folder.mkdir(parents=True)
            (folder / "candidate.glb").write_bytes(self.glb.read_bytes())
        rows = {"cup": dict(row, triangles=24000)}
        for counts, error in [
            ([1500, 750, 375], None),
            ([1501], "budget"),
            ([500, 500], "budget"),
            ([500, 400, 376], "budget"),
        ]:
            with patch.object(
                pbr, "validate", side_effect=[dict(row, triangles=n) for n in counts]
            ):
                if error:
                    with self.assertRaisesRegex(ValueError, error):
                        pbr.verify_lods(self.run, rows)
                else:
                    pbr.verify_lods(self.run, rows)
                    report = json.loads((self.run / "lods.json").read_text())
                    self.assertEqual(
                        [level["triangles"] for level in report["cup"]], counts
                    )
        with self.assertRaisesRegex(ValueError, "material mismatch"):
            pbr.verify_lods(self.run, {"cup": dict(rows["cup"], bound=3)})

    def test_sample_and_rejected_geometry(self):
        plan = pbr.prepare(None, self.run)
        self.assertEqual(
            (plan["bound"], plan["triangles"], plan["materials"]), (2, 12, 1)
        )
        for edit in (
            lambda d: d["images"][0].update(uri="../external.png"),
            lambda d: d["buffers"][0].update(uri="https://example.invalid"),
            lambda d: d["meshes"][0]["primitives"][0]["attributes"].pop("TEXCOORD_0"),
            lambda d: d["accessors"][2].update(count=999),
            lambda d: d["textures"][0].update(source=-1),
            lambda d: d["meshes"][0]["primitives"][0].update(material=5),
            lambda d: d["bufferViews"][0].update(byteLength=9999999),
        ):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                pbr.validate(changed(edit))

    def test_reject_large_texture_and_blank_render(self):
        image = Image.new("RGB", (2049, 1))
        with (
            patch("pbr.Image.open", return_value=image),
            self.assertRaisesRegex(ValueError, "2048"),
        ):
            pbr.validate(pbr.sample())
        (self.run / "imported.json").write_text(
            json.dumps(dict(textures={"a": [32, 32]}, uv=1, sections=1))
        )
        Image.new("RGB", (960, 540)).save(self.run / "PBR.png")
        with self.assertRaisesRegex(ValueError, "blank"):
            pbr.verify_preview(self.run, {"bound": 1})

    def test_bad_vertex_index(self):
        data = bytearray(pbr.sample())
        n = struct.unpack_from("<I", data, 12)[0]
        offset = json.loads(data[20 : 20 + n])["bufferViews"][3]["byteOffset"]
        data[28 + n + offset] = 255
        with self.assertRaisesRegex(ValueError, "vertex index"):
            pbr.validate(data)

    def test_views_require_front_and_match_dimensions(self):
        folder = self.run / "cup"
        folder.mkdir()
        for name in ("back", "left"):
            Image.new("RGB", (512, 512)).save(folder / f"{name}.png")
        with self.assertRaisesRegex(ValueError, "front"):
            props.reference_files(self.run, "cup")
        Image.new("RGB", (512, 512)).save(folder / "front.png")
        self.assertEqual(
            [Path(p).stem for p in props.reference_files(self.run, "cup")],
            ["front", "left", "back"],
        )
        Image.new("RGB", (511, 512)).save(folder / "right.png")
        with self.assertRaisesRegex(ValueError, "dimensions"):
            props.reference_files(self.run, "cup")

    @patch("props.cli")
    def test_fail_closed_before_generation(self, cli):
        for budget in (149, 201):
            with self.assertRaises(ValueError):
                props.plan(self.cache, self.run, budget)
        cli.assert_not_called()
        cli.return_value = {"balance": 149}
        with self.assertRaises(ValueError):
            props.plan(self.cache, self.run, 200)
        cli.assert_called_once_with("balance")

    @patch("props.cli")
    def test_reconcile_pending_resume_and_cache(self, cli):
        cli.side_effect = lambda *args: (
            {"balance": 600}
            if args == ("balance",)
            else {"dry_run": True, "valid": True, "candidates": 1}
        )
        self.glb.write_bytes(b"invalid")
        with self.assertRaises(ValueError):
            props.record(self.cache, "cup", self.task, 30, self.glb)
        props.plan(self.cache, self.run, 200)
        self.assertTrue(
            json.loads((self.run / "plan.json").read_text())["props"]["cup"]["pending"]
        )
        self.glb.write_bytes(pbr.sample())
        for _ in range(2):
            result = props.record(self.cache, "cup", self.task, 30, self.glb)
        summary = props.plan(self.cache, self.run, 200)
        self.assertEqual((summary["recorded"], summary["estimated_new"]), (30, 120))
        self.assertEqual(sum(c.args[0] == "make" for c in cli.call_args_list), 8)
        self.assertTrue(
            all(
                c.args == ("balance",) or "--dry-run" in c.args
                for c in cli.call_args_list
            )
        )
        with self.assertRaises(ValueError):
            props.record(self.cache, "chair", self.task, 30, None)
        Path(result["candidate"]).write_bytes(b"corrupted")
        with self.assertRaises(ValueError):
            props.plan(self.cache, self.run, 200)
