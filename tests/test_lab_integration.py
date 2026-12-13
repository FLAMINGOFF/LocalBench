"""End-to-end Lab CLI tests against a real loopback SSE socket, without external services."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import ThreadingTCPServer
from urllib.parse import parse_qs, urlsplit


class Chat(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with self.server.lock:
            self.server.active += 1
            self.server.calls.append((self.path, self.headers.get("Authorization"), body, self.server.active))
            sequence = len(self.server.calls)
        try:
            # For the stress suite hold all slots until every peer arrives.
            # A serial implementation would fail here, independent of timing.
            if sequence <= self.server.stress_requests:
                try:
                    self.server.slots.wait(timeout=4)
                except threading.BrokenBarrierError:
                    self.send_error(503)
                    return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for event in (
                {"choices": [{"delta": {"reasoning_content": "private-thought"}}]},
                {"choices": [{"delta": {"content": "private-output"}}]},
            ):
                self.wfile.write(b"data: " + json.dumps(event).encode() + b"\n\n")
                self.wfile.flush()
        finally:
            with self.server.lock:
                self.server.active -= 1
        if self.server.incomplete:
            return
        final = {"choices": [{"delta": {}, "finish_reason": "length"}],
                 "usage": {"prompt_tokens": 64, "completion_tokens": 8},
                 "timings": {"predicted_per_second": 35.5}}
        self.wfile.write(b"data: " + json.dumps(final).encode() + b"\n\ndata: [DONE]\n\n")


class LabIntegration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.server = ThreadingTCPServer(("127.0.0.1", 0), Chat)
        self.server.calls = []
        self.server.lock = threading.Lock()
        self.server.active = self.server.stress_requests = 0
        self.server.incomplete = False
        self.server.slots = threading.Barrier(3)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        worker = threading.Thread(target=self.server.serve_forever, args=(.01,), daemon=True)
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(worker.join, 2)
        self.addCleanup(self.server.shutdown)

    def cli(self, *args, code=0):
        process = subprocess.run(
            [sys.executable, "-m", "localbench", *args, "--json"],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=20,
            env=dict(os.environ, LOCALBENCH_HOME=str(self.home), LOCALBENCH_API_KEY="private-key"),
        )
        self.assertEqual(process.returncode, code, process.stderr)
        self.assertNotIn("private-", process.stdout + process.stderr)
        return [json.loads(line) for line in process.stdout.splitlines()]

    def test_combined_suite_waves_and_offline_community_round_trip(self):
        # Three parallel waves, then three serial calls, including one warm-up of each.
        self.server.stress_requests = 9
        events = self.cli("lab", "--backend", "openai", "--url", self.url, "--model", "qwen3:8b",
                          "--suite", "stress", "--suite", "performance", "--concurrency", "3",
                          "--repeat", "2", "--warmup", "1", "--seed", "17", "--timeout", "8",
                          "--input-tokens", "64", "--output-tokens", "8")
        self.assertEqual(events[-1]["event"], "session_end")
        self.assertEqual((events[-1]["completed"], events[-1]["total"]), (4, 4))
        run = events[-1]["run"]
        self.assertEqual([n for _, _, _, n in self.server.calls], [1, 2, 3] * 3 + [1] * 3)
        for path, auth, request, _ in self.server.calls:
            self.assertEqual((path, auth), ("/v1/chat/completions", "Bearer private-key"))
            self.assertTrue(request["stream"] and request["stream_options"]["include_usage"])
            self.assertEqual((request["seed"], request["max_tokens"]), (17, 8))

        report, = self.cli("lab-show", run)
        stress, performance = report["rows"]
        for row, width in ((stress, 3), (performance, 1)):
            self.assertEqual(row["count"], 2 * width)
            self.assertEqual([s["repeat"] for s in row["samples"]], [1] * width + [2] * width)
            self.assertTrue(all(s["calls"][0]["streamed"] for s in row["samples"]))
            self.assertEqual(len(row["waves"]), 2)
            for wave in row["waves"]:
                self.assertEqual((wave["successful"], wave["requested"]), (width, width))
                self.assertAlmostEqual(wave["throughput_tps"] * wave["wall_s"], 8 * width)
                self.assertAlmostEqual(wave["requests_s"] * wave["wall_s"], width)
            # Three simultaneous requests are one independent observation.
            self.assertEqual(row["metrics"]["throughput_tps"]["n"], 2)
            self.assertEqual(row["metrics"]["generation_tps"]["mean"], 35.5)
            self.assertGreater(row["metrics"]["ttft_s"]["mean"], 0)
        self.assertEqual([s["digest"] for s in stress["samples"] if s["slot"] == 0],
                         [s["digest"] for s in performance["samples"]])
        entry = self.home / "public.json"
        self.cli("community", "export", run, "--row", "0", "--out", entry, code=2)
        self.assertFalse(entry.exists())
        draft, = self.cli("community", "export", run, "--row", "1", "--out", entry)
        payload = json.loads(entry.read_text())
        self.assertEqual(payload, draft["entry"])
        self.assertEqual((payload["model"], payload["concurrency"], payload["repeat"]), ("qwen3:8b", 1, 2))
        self.assertEqual((payload["v"], payload["sample_count"], payload["generation_source"]), (3, 2, "server"))
        self.assertEqual((payload["actual_input_tokens"], payload["actual_output_tokens"]), (64, 8))
        self.assertEqual(payload["generation_tps"], 35.5)
        self.assertNotIn(run, entry.read_text())
        self.assertNotIn(self.url, entry.read_text())
        self.assertIn(entry.read_text().strip(), parse_qs(urlsplit(draft["url"]).query)["body"][0])
        first, = self.cli("community", "list", "--import", entry)
        second, = self.cli("community", "list", "--import", entry)
        self.assertEqual((first["imported"], second["imported"]), (1, 0))
        self.assertEqual(first["entries"], [dict(payload, source="local", issue=None, rank=None,
                                                 published=None, review="unsigned", flags=[])])
        self.assertEqual(second["entries"], first["entries"])
        overview, = self.cli("insights", "--language", "en")
        self.assertEqual([r["source"] for r in overview["records"]], ["local", "self_reported"])
        self.assertTrue(all(row["chip"] == "Unknown" for row in overview["records"]))
        self.assertTrue(all(r["source"] == "estimate" for r in overview["recommendations"]))
        self.assertEqual(len(self.server.calls), 12)

    def test_partial_stream_cannot_be_published(self):
        self.server.incomplete = True
        events = self.cli("lab", "--backend", "openai", "--model", "qwen3:8b", "--url", self.url,
                          "--repeat", "1", "--warmup", "0", code=2)
        self.assertEqual(events[-1]["status"], "failed")
        self.assertEqual(len(self.server.calls), 1)
        run = events[-1]["run"]
        report, = self.cli("lab-show", run)
        self.assertEqual(report["rows"][0]["errors"], 1)
        target = self.home / "refused.json"
        self.cli("community", "export", run, "--out", target, code=2)
        self.assertFalse(target.exists())
