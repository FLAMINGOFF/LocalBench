"""Local integrity and provenance checks. All measurements here are isolated fixtures."""
import hashlib
import io
import json
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from localbench import certificate, checkup, cli
from localbench import checkup_hardware as hardware
from localbench import checkup_reference as reference
from tests.test_checkup_hardware import example


def report(number):
    data = example()
    data["run"] = f"{number:032x}"
    data["created"] = (datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=number)).isoformat()
    data["model"] = "/private/path/DO_NOT_INCLUDE"
    raw = data["hardware"]
    raw["power"]["source"] = "AppleSmartBattery SystemLoad"
    for window in raw["windows"]["gpu"]:
        window["operations"] += number
    hardware.score(raw)
    return data


class Certificates(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.remote = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def insert(self, data):
        with closing(checkup._db(self.home)) as db:
            db.execute("INSERT INTO reports VALUES (?,?,?,?)", (data["run"], "test", data["status"], json.dumps(data)))
            db.commit()
        return data["run"]

    def issue(self, run):
        return certificate.handle(cli.arguments(["certificate", run, "--out", str(self.home / "exports")]), self.home)

    def verify(self, file, foreign=False):
        args = cli.arguments(["certificate-verify", str(file)])
        return certificate.handle(args, self.remote if foreign else self.home)

    def test_issue_export_verified_local_and_self_reported(self):
        record = report(1)
        item = self.issue(self.insert(record))
        self.assertTrue(item["valid"])
        identity = item["id"]
        self.assertEqual(item["source"], "local")
        self.assertEqual(item["score"], record["hardware"]["overall"])
        self.assertIsNone(item["percentile"])
        self.assertIn(identity, item["verification_url"])
        raw = Path(item["json"]).read_text()
        html = Path(item["html"]).read_text()
        self.assertNotIn("DO_NOT_INCLUDE", raw + html)
        self.assertNotIn("<script", html)
        self.assertIn("Content-Security-Policy", html)
        self.assertEqual(identity, hashlib.sha256(json.loads(raw)["payload"].encode()).hexdigest())
        self.assertEqual(self.verify(item["json"])["source"], "verified_local")
        external = self.verify(item["json"], True)
        self.assertTrue(external["valid"])
        self.assertEqual(external["source"], "user_submitted")
        self.assertEqual(external["sample_count"], 0)
        by_id = cli.arguments(["certificate-verify", "--id", identity])
        self.assertTrue(certificate.handle(by_id, self.home)["valid"])
        self.issue(record["run"])
        self.assertEqual(Path(item["json"]).read_text(), raw)
        self.assertEqual(Path(item["html"]).read_text(), html)

    def test_changed_score_regardless_of_recomputed_digest(self):
        item = self.issue(self.insert(report(2)))
        path = Path(item["json"])
        outer = json.loads(path.read_text())
        inner = json.loads(outer["payload"])
        inner["score"] = 100
        outer["payload"] = certificate._text(inner)
        path.write_text(certificate._text(outer))
        self.assertFalse(self.verify(path)["valid"])
        outer["id"] = certificate._sha(outer["payload"])
        path.write_text(certificate._text(outer))
        self.assertFalse(self.verify(path, True)["valid"])
        path.write_text("not a certificate")
        self.assertFalse(self.verify(path)["valid"])

    def test_incomplete_synthetic_or_unknown_evidence_cannot_issue(self):
        missing = report(1)
        missing["hardware"]["overall"] = None
        self.assertEqual(self.issue(self.insert(missing))["status"], "incomplete")
        for number, change in enumerate([
            {"synthetic": True}, {"chip": "Unknown"}, {"source": "estimate"},
            {"source": "user_submitted"}, {"status": "blocked"},
        ], 2):
            result = self.issue(self.insert({**report(number), **change}))
            self.assertFalse(result["valid"])
            self.assertIsNone(result["score"])
        fake = report(9)
        fake["hardware"]["power"]["samples"] = 1
        self.assertFalse(self.issue(self.insert(fake))["valid"])
        estimated = report(10)
        estimated["hardware"]["power"]["source"] = "estimate"
        self.assertFalse(self.issue(self.insert(estimated))["valid"])
        self.assertFalse((self.home / "certificates").exists())

    def test_percentile_excludes_other_devices_sources_duplicates_and_future(self):
        current = self.insert(report(20))
        for i in range(9):
            self.insert(report(i))
        self.insert({**report(11), "chip": "Apple M3"})
        self.insert({**report(12), "synthetic": True})
        self.insert({**report(13), "hardware": report(0)["hardware"]})
        unrelated = report(14)
        unrelated["hardware"]["power"]["source"] = "powermetrics CPU+GPU+ANE"
        self.insert(unrelated)
        self.insert(report(22))
        small = self.issue(current)
        self.assertEqual(small["sample_count"], 9)
        self.assertIsNone(small["percentile"])
        self.insert(report(10))
        large = self.issue(current)
        self.assertEqual(large["id"], small["id"])
        self.assertEqual(large["sample_count"], 10)
        self.assertEqual(large["percentile"], 100)


class Response(io.BytesIO):
    status = 200
    headers = {}


class StandardModel(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_no_implicit_download_or_profile_mutation(self):
        with patch.object(reference.urllib.request, "build_opener") as opener:
            state = reference.inspect(self.home)
            self.assertFalse(state["installed"])
            self.assertIn(state["revision"], state["url"])
            with self.assertRaises(ValueError):
                reference.configure(cli.arguments(["checkup", "--standard-reference"]), self.home)
            opener.assert_not_called()

    def test_explicit_atomic_verified_install_and_no_clobber(self):
        payload = b"fixture"
        with (patch.object(reference, "SIZE", len(payload)),
              patch.object(reference, "DIGEST", hashlib.sha256(payload).hexdigest()),
              patch.object(reference.urllib.request, "build_opener") as opener):
            target = self.home / "sample.gguf"
            for bad in (payload[:-1], payload + b"X", b"corrupt"):
                opener.return_value.open.return_value = Response(bad)
                with self.assertRaises(ValueError):
                    reference.inspect(self.home, path=target, download=True)
                self.assertFalse(target.exists())
            opener.return_value.open.return_value = Response(payload)
            result = reference.inspect(self.home, path=target, download=True)
            self.assertTrue(result["verified"])
            self.assertEqual(target.read_bytes(), payload)
            args = cli.arguments(["checkup", "--standard-reference", "--model", str(target)])
            reference.configure(args, self.home)
            self.assertEqual(args.backend, "gguf")
            self.assertEqual(args.reference, reference.DIGEST)
            self.assertEqual(args.agent_mode, "portable")
            target.write_bytes(b"keep")
            with self.assertRaises(ValueError):
                reference.inspect(self.home, path=target, download=True)
            self.assertEqual(target.read_bytes(), b"keep")

    def test_redirects_and_incompatible_modes(self):
        for url in ["http://huggingface.co/file", "https://hf.co.example.org/file", "https://localhost/path",
                    "https://user@huggingface.co/path", "file:///tmp/unsafe"]:
            with self.assertRaises(ValueError):
                reference._HTTPS().redirect_request(None, None, 302, "", {}, url)
        for flags in (["--mode", "quick"], ["--backend", "mlx"], ["--agent-mode", "native"], ["--hardware-only"]):
            with self.assertRaisesRegex(ValueError, "standard mode"):
                reference.configure(cli.arguments(["checkup", "--standard-reference", *flags]), self.home)
