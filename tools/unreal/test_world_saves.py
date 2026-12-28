import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import world_saves as saves


class WorldSavesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.live = self.folder / saves.LIVE
        self.key = str(uuid4())
        data = dict(
            version=1,
            scenario_type="narrative_world",
            tick_minutes=5,
            world_seed=0,
            models={},
            files={},
        )
        digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        metadata = json.dumps(dict(run_snapshot=dict(data=data, digest=digest)))
        with closing(sqlite3.connect(self.live)) as db, db:
            for sql in saves.schema().values():
                db.execute(sql)
            db.execute(
                "INSERT INTO simulation_runs(id,name,status,scenario_type,current_tick,tick_minutes,world_seed,was_running_before_restart,metadata,elapsed_seconds) VALUES(?, '港湾','paused','narrative_world',8,5,0,0,?,0)",
                (self.key, metadata),
            )
            db.execute(
                "INSERT INTO agents(id,run_id,name,personality,profile,status,movement,activity,current_plan) VALUES(?,?,?,'{}','{}','{}','{}','{}','{}')",
                (self.key + "-a", self.key, "小阳"),
            )
            db.execute(
                "INSERT INTO play_sessions(token_hash,role,run_id,expires) VALUES('hash','observer',?,1)",
                (self.key,),
            )

    def test_exclusive_host_lock(self):
        with saves.locked(self.folder):
            with self.assertRaises(OSError), saves.locked(self.folder):
                self.fail()
        with saves.locked(self.folder):
            self.assertEqual(saves.protect(self.folder), [(self.key, "港湾", 8, 1)])
            with closing(sqlite3.connect(self.live)) as db, db:
                db.execute("UPDATE simulation_runs SET status='draft'")
            self.assertEqual(saves.protect(self.folder), [])
            self.assertEqual(len(saves.worlds(self.folder)), 1)

    def test_export_rename_delete_restore(self):
        dest = self.folder / "导出.sqlite"
        saves.snapshot(self.live, dest)
        with self.assertRaises(ValueError):
            saves.snapshot(self.live, dest)
        with self.assertRaises(ValueError):
            saves.change(self.folder, self.key, " ")
        saves.change(self.folder, self.key, "夏日")
        self.assertEqual(saves.worlds(self.folder), [(self.key, "夏日", 8, 1)])
        saves.change(self.folder, self.key)
        self.assertEqual(saves.worlds(self.folder), [])
        saves.restore(self.folder, dest)
        self.assertEqual(saves.worlds(self.folder), [(self.key, "港湾", 8, 1)])
        with saves.connect(self.live) as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM play_sessions").fetchone(), (0,)
            )

    def test_copy_rekeys_and_deletes_only_selected(self):
        saves.change(self.folder, self.key, "新世界", duplicate=True)
        rows = saves.worlds(self.folder)
        self.assertEqual(len(rows), 2)
        clone = next(r for r in rows if r[0] != self.key)
        self.assertEqual(clone[1:], ("新世界", 8, 1))
        saves.change(self.folder, self.key)
        self.assertEqual(saves.worlds(self.folder), [clone])

    def test_legacy_backup_before_upgrade_and_once_per_version(self):
        with closing(sqlite3.connect(self.live)) as db:
            db.execute("DROP TABLE play_sessions")
        manifest = self.folder / "Release.json"
        with patch.object(saves, "ROOT", self.folder / "Client"):
            for version, count in (("old", 1), ("old", 1), ("new", 2)):
                manifest.write_text(json.dumps(dict(version=version)), encoding="utf8")
                saves.protect(self.folder)
                self.assertEqual(
                    len(list((self.folder / "Backups").glob("*.sqlite"))), count
                )

    def test_corrupt_import_does_not_change_library_and_recovery_preserves_damage(self):
        old = self.live.read_bytes()
        bad = self.folder / "bad.sqlite"
        bad.write_bytes(b"invalid")
        with self.assertRaises(sqlite3.DatabaseError):
            saves.restore(self.folder, bad)
        self.assertEqual(old, self.live.read_bytes())
        backup = saves.backup(self.folder)
        self.live.write_bytes(b"damaged")
        saves.restore(self.folder, backup)
        self.assertEqual(len(saves.worlds(self.folder)), 1)
        self.assertEqual(
            next((self.folder / "Backups").glob("*.damaged")).read_bytes(), b"damaged"
        )

    def test_occupied_and_unsafe_schema_rejected(self):
        backup = saves.backup(self.folder)
        with closing(sqlite3.connect(self.live)) as db:
            db.execute("BEGIN EXCLUSIVE")
            with self.assertRaises(sqlite3.OperationalError):
                saves.restore(self.folder, backup)
            db.rollback()
            db.execute(
                "CREATE TRIGGER extra AFTER DELETE ON agents BEGIN SELECT 1; END"
            )
        with self.assertRaises(ValueError):
            saves.protect(self.folder)

    def test_invalid_frozen_world_and_reserved_writer(self):
        backup = saves.backup(self.folder)
        with closing(sqlite3.connect(self.live)) as db:
            db.execute("BEGIN IMMEDIATE")
            with self.assertRaises(sqlite3.OperationalError):
                saves.restore(self.folder, backup)
            db.rollback()
        with closing(sqlite3.connect(backup)) as db, db:
            db.execute(
                "UPDATE simulation_runs SET metadata=json_set(metadata,'$.run_snapshot.digest','invalid')"
            )
        with self.assertRaises(ValueError):
            saves.restore(self.folder, backup)
        self.assertEqual(saves.worlds(self.folder)[0][0], self.key)

    def test_failed_replace_keeps_current(self):
        backup = saves.backup(self.folder)
        saves.change(self.folder, self.key, "保留")
        with patch.object(Path, "replace", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                saves.restore(self.folder, backup)
        self.assertEqual(saves.worlds(self.folder)[0][1], "保留")
