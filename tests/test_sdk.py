import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from localbench import extensions, vault
from localbench.sdk import LocalBench, PublicBoard, BenchError

SAMPLE = Path(__file__).resolve().parents[1] / "examples" / "receipt-plugin.json"


class Integration(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.client = LocalBench(self.root / "private home")

    def test_local_client_and_events(self):
        prior = os.getenv("LOCALBENCH_HOME")
        preview = self.client.run("demo", "demo:a", preview=True, contexts=[1024, 2048], repeat=1)
        self.assertEqual(preview["rows"], 2)
        events = []
        result = self.client.run("demo", ["demo:a", "demo:b"], ["math"], on_event=events.append, limit=2, repeat=1)
        self.assertEqual(events[-1], result)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(self.client.history()[0]["run"], result["run"])
        self.assertEqual(len(self.client.report(result["run"])["rows"]), 2)
        with self.assertRaisesRegex(BenchError, "real Lab runs"):
            self.client.diagnose(result["run"])
        with self.assertRaises(BenchError):
            self.client.report("missing")
        self.assertEqual(prior, os.getenv("LOCALBENCH_HOME"))

    def test_plugin_roundtrip_installed_receipt_and_modification(self):
        source = self.client.call("plugin", "inspect", SAMPLE)
        installed = self.client.call("plugin", "install", SAMPLE, "--sha256", source["sha256"])
        self.assertEqual(installed, self.client.call("plugin", "list")[0])
        options = (installed["name"], "--backend", "demo", "--model", "demo:a")
        result = self.client.call("plugin", "run", *options)
        self.assertEqual(result["status"], "complete")
        self.assertEqual(self.client.report(result["run"])["rows"][0]["count"], 2)
        with self.assertRaises(BenchError):
            self.client.call("plugin", "install", SAMPLE)
        Path(installed["path"]).write_text("{}\n")
        with self.assertRaises(BenchError):
            self.client.call("plugin", "preview", *options)

    def test_reject_plugin_control_fields_and_traversal(self):
        for change in ({"image": "../image.png"}, {"rubric": "local_judge"},
                       {"command": "test"}, {"url": "https://invalid.example"}):
            definition = json.loads(SAMPLE.read_bytes())
            definition["cases"][0].update(change)
            path = self.root / "sample.json"
            path.write_text(json.dumps(definition))
            with self.assertRaises(ValueError):
                extensions.inspect(path)
        with self.assertRaises(BenchError):
            self.client.call("plugin", "run", "../other", "--backend", "demo", "--model", "demo:a")

    def test_snapshot_pagination_filter_and_detail(self):
        (self.root / "pages").mkdir()
        (self.root / "scores").mkdir()
        (self.root / "index.json").write_text('{"api_version":2,"pages":2,"total":2}')
        for n in (1, 2):
            row = {"id": str(n) * 64, "backend": ("mlx", "gguf")[n-1]}
            (self.root / "pages" / f"{n}.json").write_text(json.dumps(
                dict(page=n, pages=2, total=2, entries=[row])))
            (self.root / "scores" / (row["id"] + ".json")).write_text(json.dumps(row))
        api = PublicBoard(self.root)
        self.assertEqual(list(api.entries(backend="gguf")), [row])
        self.assertEqual(api.detail(row["id"]), row)
        with self.assertRaises(ValueError):
            api.detail("../../etc")
        (self.root / "pages/2.json").write_text('{"page":2,"pages":2,"entries":[],"total":1}')
        with self.assertRaises(ValueError):
            list(api.entries())

    def test_summary_is_private_and_confirmation_is_bound_to_content(self):
        info = dict(crash_types={"EXC_CRASH": 2}, lab_states={"complete": 2}, raw="SENSITIVE", device={})
        args = argparse.Namespace(out=None, send_to=None, confirm=None)
        with patch("localbench.lab_tools.diagnostics", return_value=info), patch(
                "urllib.request.build_opener") as opener:
            report = extensions._summary(args, self.root)
            self.assertNotIn("SENSITIVE", json.dumps(report))
            opener.assert_not_called()
            args.confirm = report["sha256"]
            args.send_to = "https://collector.example/path"
            info["crash_types"]["EXC_CRASH"] += 1
            with self.assertRaises(ValueError):
                extensions._summary(args, self.root)
            opener.assert_not_called()
            args.confirm = extensions._summary(argparse.Namespace(out=None, send_to=None, confirm=None),
                                               self.root)["sha256"]
            opener.return_value.open.return_value.__enter__.return_value.status = 202
            self.assertTrue(extensions._summary(args, self.root)["sent"])
            body = opener.return_value.open.call_args.args[0].data
            self.assertEqual(hashlib.sha256(body).hexdigest(), args.confirm)

    def test_completions(self):
        for shell in ("bash", "zsh", "fish"):
            code = self.client.call("completion", shell)["script"]
            self.assertIn("standard-model", code)
            self.assertIn("performance-doctor", code)
            if shutil.which(shell):
                subprocess.run([shell, "-n"], input=code, text=True, check=True)

    def test_large_wal_backup_and_recovery_only_for_checkpoints(self):
        home = self.client.home
        home.mkdir()
        db = sqlite3.connect(home / "lab.sqlite3")
        self.addCleanup(db.close)
        db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE sessions (id TEXT PRIMARY KEY, created TEXT, meta TEXT, data TEXT);
            CREATE TABLE checkpoints(id TEXT PRIMARY KEY, plan TEXT);
        """)
        count = 10000
        run = f"{count-1:032x}"
        db.executemany("INSERT INTO sessions VALUES (?,?,?,?)", (
            (f"{i:032x}", str(i), '{"status":"running"}', json.dumps({"n": i})) for i in range(count)))
        db.execute("INSERT INTO checkpoints VALUES (?,?)", (run, "{}"))
        db.commit()
        archive, restored = self.root / "copy.zip", self.root / "restored"
        vault.backup(home, archive)
        vault.restore(archive, restored)
        with sqlite3.connect(restored / "lab.sqlite3") as copy:
            self.assertEqual(copy.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], count)
            self.assertEqual(copy.execute("PRAGMA quick_check").fetchone()[0], "ok")
            self.assertEqual(copy.execute("SELECT data FROM sessions WHERE id=?", (run,)).fetchone()[0],
                             json.dumps({"n": count-1}))
        copy.close()
        result = LocalBench(restored).call("recovery")
        self.assertEqual([row["run"] for row in result["sessions"]], [run])
        self.assertFalse(result["unreadable"])
