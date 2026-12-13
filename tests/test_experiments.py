"""Exercise real loopback HTTP batching with deterministic semantic fixtures."""

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from localbench import endpoints, experiments


class RetrievalAPI(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append((self.path, body))
        model = body["model"]
        status = 200
        if self.path == "/v1/embeddings":
            rows = []
            for index, text in enumerate(body["input"]):
                label = self.server.labels[text]
                vector = [float(i == label) * (index + 1) for i in range(12)]
                if model == "constant":
                    vector = [1.0]
                if model == "zero":
                    vector = [0.0]
                if model == "nan":
                    vector = [float("nan")]
                if model == "mismatch" and text in self.server.queries:
                    vector.append(1.0)
                rows.append({"index": index, "embedding": vector})
            result = {"data": rows[::-1], "usage": {"prompt_tokens": 42}}
        elif self.path == "/v1/rerank" and model == "fallback":
            result, status = {"error": "sensitive"}, 404
        elif self.path in ("/v1/rerank", "/rerank"):
            label = self.server.labels[body["query"]]
            scores = []
            for index, text in enumerate(body["documents"]):
                relevance = 1.0 if self.server.labels[text] == label else -0.5
                if model == "constant":
                    relevance = 0.1
                scores.append({"index": index, "relevance_score": relevance})
            if model == "bad-index":
                scores[0]["index"] = scores[1]["index"]
            if model == "partial":
                scores.pop()
            result = {"results": sorted(scores, key=lambda x: -x["relevance_score"])}
        else:
            result, status = {"error": "unexpected"}, 400
        encoded = json.dumps(result).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


class Experiments(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), RetrievalAPI)
        self.server.labels = {}
        self.server.queries = set()
        for index, (query, answer, other) in enumerate(experiments._CASES):
            self.server.labels.update({query: index, answer: index, other: index + 6})
            self.server.queries.add(query)
        self.server.requests = []
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def _evaluate(self, suite, model):
        with endpoints.Client("openai", model, url=self.url) as client:
            return experiments.evaluate(suite, client, seed=1234)

    def test_semantic_batches_reordered_by_index(self):
        for suite, batches, items in (("embedding", 3, 6), ("reranker", 6, 12)):
            with self.subTest(suite=suite):
                self.server.requests.clear()
                grade = self._evaluate(suite, "local")
                self.assertFalse(grade["synthetic"])
                self.assertTrue(grade["passed"])
                self.assertEqual(grade["details"]["ranks"], [1] * 6)
                self.assertEqual(grade["details"]["mrr"], 1.0)
                self.assertEqual(grade["details"]["recall_at_1"], 1.0)
                self.assertEqual(len(grade["calls"]), batches)
                self.assertEqual(len(self.server.requests), batches)
                for call, (_, body) in zip(grade["calls"], self.server.requests, strict=True):
                    self.assertGreater(call["items_s"], 0)
                    self.assertEqual(call["items"], items)
                    self.assertEqual(len(body.get("documents", body.get("input"))), items)
                    if suite == "embedding":
                        self.assertEqual(call["prompt_tokens"], 42)
                        self.assertEqual(grade["details"]["dimensions"], 12)
                self.assertNotIn("vectors", json.dumps(grade))
                self.assertNotIn("basil", json.dumps(grade))

    def test_constant_embeddings_or_scores_cannot_pass(self):
        for suite in ("reranker", "embedding"):
            result = self._evaluate(suite, "constant")
            self.assertFalse(result["passed"])
            self.assertEqual(result["details"]["recall_at_1"], 0.0)
            self.assertAlmostEqual(result["details"]["mrr"], 1 / 12)

    def test_missing_rank_route_falls_back_on_same_origin(self):
        self.assertTrue(self._evaluate("reranker", "fallback")["passed"])
        paths = [path for path, _ in self.server.requests]
        self.assertEqual(paths[:2], ["/v1/rerank", "/rerank"])

    def test_invalid_measurements_fail_safely(self):
        for model in ("zero", "nan", "mismatch"):
            with self.subTest(model=model), self.assertRaises(RuntimeError):
                self._evaluate("embedding", model)
        for model in ("bad-index", "partial"):
            with self.subTest(model=model), self.assertRaises(RuntimeError):
                self._evaluate("reranker", model)

    def test_demo_is_deterministic_and_labelled(self):
        for suite in ("embedding", "reranker"):
            grade = experiments.evaluate(suite, None)
            self.assertTrue(grade["synthetic"])
            self.assertTrue(grade["passed"])
            self.assertEqual(grade, experiments.evaluate(suite, None))
            self.assertNotEqual(experiments.digest(suite, 23), experiments.digest(suite, 42))
        self.assertEqual(self.server.requests, [])
