"""Private answers must never be copied into a public result, including on restore."""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from localbench import cli


class Review(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root = Path(self.t.name)
        self.home = self.root / "db"
        self.enterContext(patch.dict(os.environ, LOCALBENCH_HOME=str(self.home)))

    def call(self, *words, code=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = cli.main([*map(str, words), "--json"])
        self.assertEqual(status, code, err.getvalue() or out.getvalue()[-500:])
        return json.loads((err if code else out).getvalue().splitlines()[-1])

    def demo(self, *flags):
        return self.call("lab", "--backend", "demo", "--model", "demo:a", "--model", "demo:b",
                         "--suite", "math", "--repeat", 1, "--limit", 3, *flags)["run"]

    def test_retention_review_mark_export_and_delete(self):
        hidden = self.demo()
        self.assertEqual(self.call("review-list"), [])
        self.call("review", hidden, code=2)
        run = self.demo("--retain-cases")
        original = self.call("lab-show", run)
        page = self.call("review", run, "--limit", 1, "--offset", 1)
        self.assertEqual((page["count"], len(page["groups"])), (3, 1))
        a, b = page["groups"][0]["answers"]
        self.assertNotEqual(a["key"], b["key"])
        self.assertEqual(a["prompt"], b["prompt"])
        self.assertEqual(a["group"], b["group"])
        self.call("review", run, "--mark", a["key"], "--verdict", "fail", "--note", "private-marker")
        filtered = self.call("review", run, "--filter", "fail")
        self.assertTrue(any(answer["note"] == "private-marker" for g in filtered["groups"] for answer in g["answers"]))
        self.assertEqual(original, self.call("lab-show", run))
        export = self.root / "answers.jsonl"
        self.call("review", run, "--out", export)
        self.assertEqual(len(export.read_text().splitlines()), 6)
        self.assertEqual(export.stat().st_mode & 0o777, 0o600)
        self.call("review", run, "--out", export, code=2)
        self.call("lab-manage", "delete", run)
        self.assertEqual(list((self.home / "reviews").iterdir()), [])
        self.assertEqual(self.call("review-list"), [])

    def test_history_migration_and_classic_answers(self):
        run = self.demo("--retain-cases")
        plan = self.root / "plan.json"
        self.call("plan", "--a", "demo:a", "--b", "demo:b", "--retain-raw", "--out", plan)
        classic = self.call("run", plan)["run"]
        self.assertTrue(self.call("review", classic)["groups"])
        self.call("checkup-history")
        (self.home / "private.key").write_text("leave behind")
        output = self.root / "transfer.zip"
        self.call("backup", "--out", output)
        self.call("backup", "--out", output, code=2)
        self.assertEqual(output.stat().st_mode & 0o777, 0o600)
        with zipfile.ZipFile(output) as z:
            self.assertEqual(set(z.namelist()), {"manifest.json", "lab.sqlite3", "history.sqlite3",
                                               "checkups.sqlite3", f"reviews/{run}.jsonl"})
        copy = self.root / "restored"
        self.call("restore", output, "--into", copy)
        self.call("restore", output, "--into", copy, code=2)
        self.call("restore", output, "--into", self.home, code=2)
        before = self.call("review", run)
        with patch.dict(os.environ, LOCALBENCH_HOME=str(copy)):
            self.assertEqual(before, self.call("review", run))
            self.assertEqual(self.call("history")[0]["run"], classic)
            self.assertEqual(self.call("lab-history")[0]["run"], run)

    def test_restore_rejects_corruption_and_unexpected_entry(self):
        self.demo()
        archive = self.root / "db.zip"
        self.call("backup", "--out", archive)
        copy = self.root / "new"
        with zipfile.ZipFile(archive) as z:
            index = z.read("manifest.json")
        broken = self.root / "bad.zip"
        with zipfile.ZipFile(broken, "w") as z:
            z.writestr("manifest.json", index)
            z.writestr("lab.sqlite3", b"corrupt")
        self.call("restore", broken, "--into", copy, code=2)
        with zipfile.ZipFile(archive, "a") as z:
            z.writestr("../misplaced", b"x")
        self.call("restore", archive, "--into", copy, code=2)
        self.assertFalse(copy.exists())
        self.assertFalse((self.root / "misplaced").exists())

    def test_workload_never_promotes_old_answers_or_hidden_fields(self):
        path = self.root / "logs.jsonl"
        rows = [dict(messages=[{"role": key, "content": val} for key, val in [
            ("user", "mail a@example.com"), ("assistant", "Got it"), ("user", "Tell /Users/anna/data"),
            ("assistant", "never-use-this")]], token="private"),
                dict(prompt="Value of 2+2?", expected="4"), dict(prompt="Value of 2+2?", expected="4")]
        path.write_text("\n".join(map(json.dumps, rows)))
        result = self.call("workload", path)
        self.assertEqual((result["count"], result["duplicates"], result["labelled"]), (2, 1, 1))
        self.assertNotIn("path", result)
        dest = self.root / "clean.jsonl"
        self.call("workload", path, "--out", dest)
        for leak in ("never-use-this", "a@example.com", "/Users", "private"):
            self.assertNotIn(leak, dest.read_text())
        r = self.call("lab", "--backend", "demo", "--model", "demo:a", "--suite", "custom",
                      "--dataset", dest, "--repeat", 1)
        row = self.call("lab-show", r["run"])["rows"][0]
        self.assertEqual((row["count"], row["judged"], row["unverified"]), (2, 1, 1))
        path.write_text('{"messages":[{"role":"system","content":"secret123"}]}')
        self.assertNotIn("secret123", self.call("workload", path, code=2)["error"])

    def test_invalid_inputs(self):
        self.call("review", "../history", code=2)
        self.call("review", "a"*32, "--mark", "bad", code=2)
        self.call("review", "a"*32, "--limit", 51, code=2)
        self.call("backup", "--out", self.root / "empty.zip", code=2)
        self.assertFalse((self.root / "empty.zip").exists())
