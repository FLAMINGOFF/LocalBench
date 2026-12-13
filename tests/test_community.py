"""Offline exercise of the export → GitHub draft → public board wire format."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit

from localbench import community


def fixture(tps=45.0, **settings):
    workload = dict(context=8192, input_tokens=256, output_tokens=128, concurrency=1,
                    seed=0, repeat=3, warmup=1)
    workload.update(settings)
    count = workload["repeat"]
    stats = {k: dict(mean=v, n=count) for k, v in
             [("ttft_s", .24), ("total_s", 3.1), ("generation_tps", tps)]}
    samples = [dict(repeat=i, digest=f"{i:064x}", status="ok", calls=[dict(
        ttft_s=.24, total_s=3.1, generation_tps=tps, generation_source="native",
        prompt_tokens=256, completion_tokens=120, cache_hits=0,
    )]) for i in range(1, count + 1)]
    return dict(
        version="0.3.0", backend="mlx", synthetic=False, status="complete",
        run="private-run", created="private-time", settings=workload,
        device=dict(chip="Apple M5 Ultra", physical=512 << 30, uuid="private-id"),
        rows=[dict(suite="performance", status="complete", model="/Users/private-account/Qwen3-32B-4bit",
                   errors=0, count=count, identity=dict(digest="a" * 64, engine="mlx", version="0.32.2", key="private-auth", bits=4),
                   samples=samples,
                   prompt="private-prompt", raw="private-reply", metrics=stats)],
    )


def issue(export):
    link = urlsplit(export["url"])
    fields = {k: v[0] for k, v in parse_qs(link.query).items()}
    return dict(fields, user={"login": "private-author"}, number=123, state="open")


class CommunityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(community.os.environ, LOCALBENCH_COMMUNITY_TOKEN="", GH_TOKEN="unrelated")
        env.start()
        self.addCleanup(env.stop)
        self.home = Path(tmp.name)
        self.file = self.home / "entry.json"

    @patch.object(community.http.client, "HTTPSConnection", side_effect=AssertionError("unexpected network"))
    def test_export_is_manual_and_redacted(self, _):
        draft = community.export(fixture(), self.file)
        link = urlsplit(draft["url"])
        self.assertEqual((link.scheme, link.netloc, link.path),
                         ("https", "github.com", "/FLAMINGOFF/LocalBench/issues/new"))
        self.assertEqual(set(parse_qs(link.query)), {"title", "body"})
        self.assertEqual(draft["entry"], json.loads(self.file.read_text()))
        self.assertIn(self.file.read_text().strip(), issue(draft)["body"])
        self.assertNotIn("private-", issue(draft)["body"])
        self.assertEqual(draft["entry"]["model"], "qwen3-32b-4bit")
        self.assertEqual(draft["entry"]["memory_gib"], 512)
        self.assertIsNone(draft["entry"]["throughput_tps"])
        self.assertFalse(self.file.stat().st_mode & 0o077)
        self.assertEqual(community.board(self.home)["entries"], [])
        config = fixture()
        config["device"]["chip"] = "private-serial"
        config["rows"][0]["model"] = "/Users/private-account/private-name"
        self.assertNotIn("private-", issue(community.export(config, self.file))["body"])
        config["backend"] = "openai"
        config["rows"][0]["model"] = "https://private-host/v1/gpt-4"
        exported = community.export(config, self.file)["entry"]
        self.assertEqual((exported["chip"], exported["memory_gib"], exported["model"]), ("Unknown", 0, "other"))

    def test_reject_synthetic_failed_and_ineligible_rows(self):
        for override in (dict(synthetic=True), dict(backend="demo"), dict(status="paused")):
            with self.assertRaises(ValueError):
                community.export(fixture() | override, self.file)
        for bad in (dict(status="failed"), dict(errors=1), dict(suite="custom"), dict(count=0)):
            report = fixture()
            report["rows"].insert(0, report["rows"][0] | bad)
            for index in (0, -1, True, 2):
                with self.assertRaises(ValueError):
                    community.export(report, self.file, row=index)
            self.assertEqual(community.export(report, self.file, row=1)["entry"]["suite"], "performance")
        for bad in (0, -1, True, float("inf"), float("nan"), None):
            with self.assertRaises(ValueError):
                community.export(fixture(bad), self.file)

    def test_core_metrics_must_cover_every_repetition(self):
        for key in ("ttft_s", "generation_tps", "total_s"):
            report = fixture()
            report["rows"][0]["metrics"][key]["n"] = 1
            with self.assertRaises(ValueError):
                community.export(report, self.file)
        report = fixture()
        report["rows"][0]["metrics"]["throughput_tps"] = {"mean": 80, "n": 2}
        entry = community.export(report, self.file)["entry"]
        self.assertEqual(entry["sample_count"], 3)
        self.assertIsNone(entry["throughput_tps"])
        report["rows"][0]["samples"].pop()
        with self.assertRaises(ValueError):
            community.export(report, self.file)

    def test_variants_and_noncomparable_rows(self):
        report = fixture()
        r = report["rows"][0]
        r["variant"] = dict(model="llama3:8b", backend="gguf", context=4096, concurrency=2)
        entry = community.export(report, self.file)["entry"]
        self.assertEqual((entry["model"], entry["backend"], entry["context"], entry["concurrency"]),
                         ("llama3:8b", "gguf", 4096, 2))
        for field, value in [("draft", "private-model"), ("kv_type", "q8_0")]:
            r["variant"][field] = value
            with self.assertRaises(ValueError):
                community.export(report, self.file)
            del r["variant"][field]
        for item in r["samples"]:
            item["calls"][0]["generation_source"] = "estimated"
        estimated = community.export(report, self.file)["entry"]
        self.assertNotEqual(estimated["cohort"], entry["cohort"])
        self.assertIsNone(community.board(self.home, source=self.file)["entries"][0]["rank"])

    def test_observed_lengths_and_cache_state_change_cohort(self):
        report = fixture()
        original = community.export(report, self.file)["entry"]
        calls = [s["calls"][0] for s in report["rows"][0]["samples"]]
        calls[0]["completion_tokens"] -= 1
        calls[1]["completion_tokens"] += 1
        variant = community.export(report, self.file)["entry"]
        self.assertEqual(variant["actual_output_tokens"], original["actual_output_tokens"])
        self.assertNotEqual(variant["cohort"], original["cohort"])
        calls[0]["cache_hits"] = 2
        self.assertNotEqual(community.export(report, self.file)["entry"]["cohort"], variant["cohort"])
        calls[0]["completion_tokens"], calls[1]["completion_tokens"] = 129, 111
        self.assertFalse(community.comparable(community.export(report, self.file)["entry"]))
        calls[1].pop("prompt_tokens")
        missing = community.export(report, self.file)["entry"]
        self.assertIsNone(missing["actual_input_tokens"])
        self.assertFalse(community.comparable(missing))

    @patch.object(community, "_page")
    def test_v1_cache_and_github_issue_stay_readable_unranked(self, page):
        current = community.export(fixture(), self.file)["entry"]
        legacy = {k: v for k, v in current.items() if k in community._FIELDS - {"id", "cohort"}}
        legacy = community._seal(dict(legacy, v=1))
        self.file.write_text(json.dumps(legacy))
        first = community.board(self.home, source=self.file)["entries"][0]
        self.assertIsNone(first["rank"])
        page.return_value = [dict(title="[LocalBench benchmark v1] " + legacy["id"][:12],
                                  body="<!-- localbench-v1 -->\n```json\n" + json.dumps(legacy) + "\n```",
                                  state="open", number=5)]
        actual = community.board(self.home, sync=True)["entries"]
        self.assertEqual(actual, [dict(first, source="github", issue=5)])

    @patch.object(community.http.client, "HTTPSConnection", side_effect=AssertionError("unexpected network"))
    def test_import_board_and_recompute_cohort_ranks(self, _):
        values = [community.export(r, self.file)["entry"] for r in
                  (fixture(), fixture(70), fixture(81, seed=2), fixture(82, repeat=6))]
        self.file.write_text(json.dumps([*values, values[0]]))
        board = community.board(self.home, source=self.file)
        self.assertEqual((board["imported"], board["rejected"], board["synced"]), (4, 0, False))
        self.assertEqual({r["generation_tps"]: r["rank"] for r in board["entries"]},
                         {45: 2, 70: 1, 81: 1, 82: 1})
        self.assertEqual(community.board(self.home, source=self.file)["imported"], 0)
        self.assertEqual(community.board(self.home)["entries"], board["entries"])
        board["entries"][0].update(rank=999, source="github", issue=45)
        self.file.write_text(json.dumps(board))
        shared = community.board(self.home / "peer", source=self.file)
        self.assertEqual(shared["imported"], 4)
        self.assertTrue(all(e["rank"] < 999 and e["issue"] is None and e["source"] == "local"
                            for e in shared["entries"]))

    def test_cache_and_import_are_untrusted(self):
        good = community.export(fixture(), self.file)["entry"]
        invalid = [None, [], dict(good, synthetic=True), dict(good, backend="demo"),
                   dict(good, status="failed"), dict(good, generation_tps=1e7),
                   dict(good, model="private-project"), dict(good, prompt="private-prompt"),
                   dict(good, cohort="forged"), dict(good, chip="private-id")]
        self.file.write_text(json.dumps([*invalid, good]))
        board = community.board(self.home, source=self.file)
        self.assertEqual((board["imported"], board["rejected"]), (1, len(invalid)))
        cache = self.home / "community-v1.json"
        self.assertNotIn("private-", cache.read_text())
        for data in ('{"a":1,"a":2}', " " * (community._LIMIT + 1), "[" * 1500):
            self.file.write_text(data)
            with self.assertRaises(ValueError):
                community.board(self.home, source=self.file)
        cache.write_text(json.dumps(dict(local=[dict(good, chip="private-id")], github=[])))
        with self.assertRaises(ValueError):
            community.board(self.home)

    @patch.object(community, "_page")
    def test_sync_discards_github_metadata_and_closed_issues(self, page):
        submission = issue(community.export(fixture(), self.file))
        self.file.write_text(json.dumps(community.export(fixture(40), self.file)["entry"]))
        community.board(self.home, source=self.file)
        page.return_value = [
            dict(title="normal issue"), dict(submission, pull_request={}),
            dict(submission, body="malformed"), dict(submission, body="x" * 3000),
            dict(submission, title=submission["title"][:-1]),
            dict(submission, body=submission["body"].replace("\n", "\r\n")), submission,
        ]
        board = community.board(self.home, sync=True)
        self.assertEqual((board["imported"], board["rejected"], board["synced"]), (1, 3, True))
        self.assertEqual([r["issue"] for r in board["entries"]], [123, None])
        self.assertNotIn("private-", (self.home / "community-v1.json").read_text())
        page.side_effect = RuntimeError("unavailable")
        with self.assertRaises(RuntimeError):
            community.board(self.home, sync=True)
        self.assertEqual(community.board(self.home)["entries"], board["entries"])
        page.side_effect = None
        page.return_value = []
        entries = community.board(self.home, sync=True)["entries"]
        self.assertEqual([r["source"] for r in entries], ["local"])

    @patch.object(community.http.client, "HTTPSConnection")
    def test_only_fixed_public_https_origin_size_pages_and_no_redirect(self, connection):
        response = MagicMock(status=200)
        response.read.side_effect = [json.dumps([{"number": i} for i in range(community._PAGE_SIZE)]).encode(),b"[]"]
        connection.return_value.getresponse.return_value.__enter__.return_value = response
        community.board(self.home, sync=True)
        self.assertEqual(connection.call_count, 2)
        response.read.side_effect = None
        self.assertEqual(connection.call_args.args, ("api.github.com",))
        self.assertEqual(connection.call_args.kwargs["timeout"], 6)
        response.read.assert_called_with(community._LIMIT + 1)
        for n, call in enumerate(connection.return_value.request.call_args_list, 1):
            self.assertEqual(call.args[0], "GET")
            self.assertTrue(call.args[1].startswith("/repos/FLAMINGOFF/LocalBench/issues?"))
            self.assertTrue(call.args[1].endswith(f"&page={n}"))
            self.assertEqual(set(call.kwargs["headers"]), {"User-Agent", "Accept"})
        for status, data in ((302, b"[]"), (403, b"[]"), (200, b" " * (community._LIMIT + 1))):
            response.status, response.read.return_value = status, data
            before = connection.call_count
            with self.assertRaises(RuntimeError):
                community.board(self.home, sync=True)
            self.assertEqual(connection.call_count, before + 1)

    @patch.object(community.http.client, "HTTPSConnection")
    def test_only_dedicated_sync_token_and_rate_limit(self, connection):
        response = MagicMock(status=200)
        response.read.return_value = b"[]"
        connection.return_value.getresponse.return_value.__enter__.return_value = response
        with patch.dict(community.os.environ, LOCALBENCH_COMMUNITY_TOKEN="read-only-fixture"):
            outcome = community.board(self.home, sync=True)
            headers = connection.return_value.request.call_args.kwargs["headers"]
            self.assertEqual(headers["Authorization"], "Bearer read-only-fixture")
            self.assertNotIn("read-only-fixture", json.dumps(outcome))
            self.assertNotIn("read-only-fixture", (self.home / "community-v1.json").read_text())
            response.status = 403
            response.getheader.return_value = "0"
            with self.assertRaisesRegex(RuntimeError, "读取次数"):
                community.board(self.home, sync=True)

    def test_v3_hashes_keep_distinct_runtimes_and_weights_apart(self):
        report = fixture()
        row = report["rows"][0]
        hashes = set()
        for key, value in (("engine", "mlx"), ("digest", "b" * 64), ("version", "0.33"),
                           ("binary_digest", "c" * 64), ("template", "a private template")):
            row["identity"][key] = value
            entry = community.measurement(report, 0)
            self.assertTrue(community.comparable(entry))
            self.assertNotIn("private", str(entry))
            hashes.add(entry["cohort"])
        self.assertEqual(len(hashes), 5)
        for key in ("bits", "digest", "engine"):
            value = row["identity"].pop(key)
            self.assertFalse(community.comparable(community.measurement(report, 0)))
            row["identity"][key] = value
        report["settings"]["think"] = True
        self.assertNotIn(community.measurement(report, 0)["cohort"], hashes)
        row["samples"][0]["calls"][0]["ttft_s"] = .7
        with self.assertRaises(ValueError):
            community.measurement(report, 0)

    def test_legacy_v2_and_outliers_never_take_rank(self):
        entries = [community.measurement(fixture(tps), 0) for tps in (40, 41, 42, 43, 950, 1e6)]
        legacy = {k: v for k, v in entries[0].items() if k not in {*community._PROOF, "id", "cohort"}}
        legacy = community._seal(dict(legacy, v=2))
        self.file.write_text(json.dumps([*entries, legacy]))
        result = community.board(self.home, source=self.file)
        self.assertEqual(result["imported"], 7)
        self.assertEqual(sorted(e["rank"] for e in result["entries"] if e["rank"]), [1, 2, 3, 4])
        self.assertEqual({e["review"] for e in result["entries"] if e["rank"] is None}, {"legacy", "flagged"})
        self.assertEqual({f for e in result["entries"] for f in e["flags"]}, {"cohort_outlier", "extreme_rate"})

    @unittest.skipIf(community.community_proof.Ed25519PublicKey is None, "cryptography required for signing")
    def test_ed25519_tampering_and_explicit_trust(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
        key = Ed25519PrivateKey.generate()
        private = self.home / "private.pem"
        private.write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
        private.chmod(0o644)
        with self.assertRaises(ValueError):
            community.export(fixture(), self.file, sign_key=private)
        private.chmod(0o600)
        with self.assertRaises(ValueError):
            community.export(fixture(), private, sign_key=private)
        signed = community.export(fixture(), self.file, sign_key=private)["entry"]
        self.assertNotIn("PRIVATE", self.file.read_text())
        self.assertNotIn("private", self.file.read_text())
        original = community.board(self.home, source=self.file)["entries"][0]
        self.assertEqual(original["review"], "signed")
        pin = community.hashlib.sha256(key.public_key().public_bytes_raw()).hexdigest()
        with patch.dict(community.os.environ, LOCALBENCH_TRUSTED_KEYS=pin):
            self.assertEqual(community.board(self.home)["entries"][0]["review"], "trusted")
        with patch.object(community.community_proof, "Ed25519PublicKey", None):
            unavailable, = community.board(self.home)["entries"]
            self.assertEqual((unavailable["review"], unavailable["rank"]), ("unavailable", None))
        changed = {k: v for k, v in signed.items() if k not in ("id", "cohort")}
        changed = community._seal(dict(changed, generation_tps=48))
        unsigned = community.measurement(fixture(), 0)
        malicious = dict(signed, signature=dict(signed["signature"], extra="private"))
        self.file.write_text(json.dumps([unsigned, changed, malicious]))
        result = community.board(self.home, source=self.file)
        self.assertEqual((result["imported"], result["rejected"]), (0, 2))
        self.assertEqual(result["entries"], [original])

    @patch.object(community, "_page")
    def test_public_timestamp_from_github_only(self, page):
        submission = issue(community.export(fixture(), self.file))
        page.return_value = [dict(submission, created_at="2026-12-12T11:23:45Z")]
        result = community.board(self.home, sync=True)
        self.assertEqual(result["entries"][0]["published"], "2026-12-12T11:23:45Z")
        self.file.write_text(json.dumps(result))
        entry, = community.board(self.home / "peer", source=self.file)["entries"]
        self.assertIsNone(entry["published"])
