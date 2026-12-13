import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from localbench import cli, planning


class CLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.plan = str(self.home / "test plan.json")
        self.enterContext(patch.dict(os.environ, LOCALBENCH_HOME=temp.name))

    def command(self, *args, status=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = cli.main([*args, "--json"])
        self.assertEqual(result, status, err.getvalue() + out.getvalue()[-250:])
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def test_report_identical_after_reopen_and_explicit_retention(self):
        plan, = self.command("plan", "--a", "demo:a", "--retain-raw", "--out", self.plan)
        self.assertEqual(planning.load_plan(self.plan), plan)
        events = self.command("run", self.plan)
        self.assertEqual([e["seq"] for e in events], list(range(1, len(events) + 1)))
        run = events[-1]["run"]
        args = ["report", run, "--out", str(self.home)]
        files, = self.command(*args)
        original = {fmt: Path(path).read_bytes() for fmt, path in files.items()}
        self.command(*args)
        self.assertEqual(original, {fmt: Path(path).read_bytes() for fmt, path in files.items()})
        self.assertNotIn("raw", json.loads(original["json"])["attempts"][0])
        raw_files, = self.command(*args, "--include-raw")
        self.assertIn("raw", json.loads(Path(raw_files["json"]).read_text())["attempts"][0])
        self.assertNotEqual(raw_files, files)
        self.command("resume", run, status=2)
        child = self.command("repeat", run)[-1]["run"]
        history, = self.command("history")
        self.assertEqual(history[0]["parent"], run)
        self.assertEqual(history[0]["run"], child)
        self.assertEqual(len(history), 2)

    def test_manifest_edit_rejected(self):
        plan, = self.command("plan", "--a", "demo:b", "--out", self.plan)
        plan["options"]["temperature"] = 1
        Path(self.plan).write_text(json.dumps(plan))
        self.command("run", self.plan, status=2)
        self.assertEqual(self.command("history"), [[]])

    def test_schedule_only_once(self):
        self.command("plan", "--a", "demo:a", "--out", self.plan)
        args = ["schedule", self.plan, "--zone", "Australia/Melbourne",
                "--start", "2000-01-01T22:00", "--end", "2000-01-02T07:00"]
        self.assertEqual(self.command(*args, status=2)[-1]["status"], "expired")
        self.command(*args, status=2)
        self.assertEqual(len(self.command("history")[0]), 1)

    def test_changed_repeat_requires_review(self):
        self.command("plan", "--a", "demo:a", "--out", self.plan)
        run = self.command("run", self.plan)[-1]["run"]
        with patch.object(planning, "changes", return_value=["A.template"]):
            events = self.command("repeat", run, status=2)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["status"], "paused")
        self.assertEqual(events[0]["parent"], run)
        self.assertEqual(self.command("resume", events[0]["run"])[-1]["status"], "complete")
