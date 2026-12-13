"""All publication tests are isolated from GitHub and third-party services."""
import http.client
import json
import os
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from unittest.mock import MagicMock, patch

from localbench import community, community_relay
from tests.test_community import fixture, issue


class SubmissionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.file = self.home / "entry.json"
        self.entry = community.export(fixture(), self.file)
        env = patch.dict(os.environ, LOCALBENCH_COMMUNITY_TOKEN="reader", GH_TOKEN="ambient",
                         LOCALBENCH_SUBMISSION_TOKEN="")
        env.start()
        self.addCleanup(env.stop)

    @patch("localbench.community._https")
    def test_only_explicit_consent_and_dedicated_token(self, connect):
        with self.assertRaises(ValueError):
            community.submit(self.file)
        with self.assertRaises(ValueError):
            community.submit(self.file, acknowledge_public_account=True)
        connect.assert_not_called()
        response = MagicMock(status=201)
        response.read.return_value = b'{"number":43,"user":{"login":"private"}}'
        connect.return_value.getresponse.return_value.__enter__.return_value = response
        with patch.dict(os.environ, LOCALBENCH_SUBMISSION_TOKEN="write"):
            result = community.submit(self.file, acknowledge_public_account=True)
            self.assertEqual(result["issue"], 43)
            self.assertNotIn("private", str(result))
            connect.assert_called_once_with("api.github.com", 15)
            call = connect.return_value.request.call_args
            self.assertEqual(call.args, ("POST", "/repos/FLAMINGOFF/LocalBench/issues"))
            self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer write")
            expected = issue(self.entry)
            self.assertEqual(json.loads(call.kwargs["body"]),
                             {k: expected[k] for k in ("title", "body")})
            response.status = 307
            with self.assertRaises(RuntimeError):
                community.submit(self.file, acknowledge_public_account=True)
            self.assertEqual(connect.call_count, 2)
            self.file.write_text(json.dumps(dict(self.entry["entry"], name="private")))
            with self.assertRaises(ValueError):
                community.submit(self.file, acknowledge_public_account=True)
            self.assertEqual(connect.call_count, 2)

    @patch("localbench.community._https")
    def test_relay_never_inherits_auth(self, connect):
        with patch.dict(os.environ, LOCALBENCH_SUBMISSION_TOKEN="secret"):
            for host in ("http://relay.example", "https://u@relay.example", "https://relay.example?query",
                         "https://relay.example/x"):
                with self.assertRaises(ValueError):
                    community.submit(self.file, acknowledge_public_account=True, relay=host+"/v1/submissions")
            connect.assert_not_called()
            reply = MagicMock(status=202)
            reply.read.return_value = json.dumps({"id": self.entry["entry"]["id"]}).encode()
            connect.return_value.getresponse.return_value.__enter__.return_value = reply
            relay = "https://relay.example/v1/submissions"
            result = community.submit(self.file, acknowledge_public_account=True, relay=relay)
            self.assertEqual(result["status"], "queued")
            call = connect.return_value.request.call_args
            self.assertNotIn("Authorization", call.kwargs["headers"])
            self.assertEqual(json.loads(call.kwargs["body"]), self.entry["entry"])
            reply.status = 302
            with self.assertRaises(RuntimeError):
                community.submit(self.file, acknowledge_public_account=True, relay=relay)
            self.assertEqual(connect.call_count, 2)

    def test_private_inbox_deduplication_and_limits(self):
        root = self.home / "inbox"
        with community_relay.server(root, port=0, capacity=1) as service:
            worker = Thread(target=service.serve_forever, daemon=True)
            worker.start()
            try:
                def post(raw):
                    conn = http.client.HTTPConnection(*service.server_address, timeout=4)
                    conn.request("POST", "/v1/submissions", body=raw, headers={"Content-Type": "application/json"})
                    with conn.getresponse() as result:
                        return result.status, json.loads(result.read())

                raw = self.file.read_bytes()
                self.assertEqual(post(b" " * 4097)[0], 413)
                self.assertEqual(post(b'{"username":"private"}')[0], 400)
                self.assertEqual(post(raw), (202, {"id": self.entry["entry"]["id"]}))
                self.assertEqual(post(raw)[0], 409)
                self.assertEqual(post(community._json(community.measurement(fixture(50), 0)))[0], 503)
                (file,) = root.glob("*.json")
                self.assertEqual(file.read_bytes(), raw)
                self.assertFalse(file.stat().st_mode & 0o077)
            finally:
                service.shutdown()
                worker.join()

    def test_replayed_evidence_excluded_from_ranks(self):
        clean = self.entry["entry"]
        altered = community._seal({k: v for k, v in dict(clean, generation_tps=91).items()
                                   if k not in ("id", "cohort")})
        ranked = community._rank({"local": [], "github": [
            {"issue": 5, "entry": altered}, {"issue": 1, "entry": clean}]})
        self.assertEqual([r["rank"] for r in ranked], [None, 1])
        self.assertEqual(ranked[0]["flags"], ["duplicate_evidence"])
