"""Loopback-only backend integration with no model downloads."""

import hashlib
import json
import os
import struct
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import TCPServer, ThreadingMixIn
from unittest.mock import patch

import psutil

from localbench import endpoints

MESSAGES = [{"role": "user", "content": "prompt"}]


class API(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, body, status=200, kind="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.server.requests.append((self.path, self.headers.get("Authorization"), None))
        if self.path == "/v1/models":
            self.respond(b'{"data":[{"id":"local"},{"id":"model:cloud"}]}')
        else:
            self.send_response(302)
            self.send_header("Location", "/v1/models")
            self.end_headers()

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append((self.path, self.headers.get("Authorization"), data))
        if self.path == "/apply-template":
            self.respond(b'{"prompt":"rendered"}')
            return
        if self.path == "/tokenize":
            self.respond(b'{"tokens":[1,2,3]}')
            return
        model = data["model"]
        if model == "busy":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.server.busy.set()
            self.server.release.wait(3)
            return
        if model == "error":
            self.respond(b'{"error":"sensitive marker"}', 401)
            return
        if model == "legacy":
            if data["stream"]:
                self.respond(b'{"error":"stream unsupported"}', 422)
            else:
                self.respond(b'{"choices":[{"message":{"content":"ok"}}]}')
            return
        if model == "tools":
            deltas = [
                {
                    "tool_calls": [
                        {
                            "id": "t",
                            "index": 0,
                            "type": "function",
                            "function": {"name": "calc", "arguments": '{"a":'},
                        }
                    ]
                },
                {"tool_calls": [{"index": 0, "function": {"arguments": "4}"}}]},
            ]
        elif model in ("estimate", "hidden"):
            deltas = [{"content": "a"}, {"content": "b"}]
            if model == "hidden":
                deltas.insert(0, {"reasoning_content": "hidden"})
        else:
            deltas = [{"reasoning_content": "hidden"}, {"content": "   "}, {"content": "结果"}]
        chunks = [{"choices": [{"delta": d}]} for d in deltas]
        if model != "broken":
            chunks.append(
                {
                    "choices": [],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 7},
                    "timings": {"predicted_per_second": 21.5},
                }
            )
        if model in ("estimate", "hidden"):
            del chunks[-1]["timings"]
        data = b": heartbeat\n\n" + b"".join(
            b"data: " + json.dumps(chunk).encode() + b"\n\n" for chunk in chunks
        )
        if model != "broken":
            data += b"data: [DONE]\n\n"
        self.respond(data, kind="text/event-stream")


class Server(ThreadingMixIn, TCPServer):
    daemon_threads = True


class Endpoints(unittest.TestCase):
    def setUp(self):
        self.server = Server(("127.0.0.1", 0), API)
        self.server.requests = []
        self.server.busy = threading.Event()
        self.server.release = threading.Event()
        self.url = f"http://localhost:{self.server.server_address[1]}"
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.release.set)
        worker = threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True)
        worker.start()

    def test_reject_remote_credentials_proxies_redirects(self):
        for url in (
            "http://127.0.0.1.example.org/v1",
            "http://example.com:8000",
            "http://127.0.0.1@localhost",
            "https://localhost?api-key=secret",
            "http://[2001:db8::1]:80",
            "file:///tmp",
            "http://127.1",
        ):
            with self.assertRaises(ValueError):
                endpoints.Client("openai", "model", url=url)
        with self.assertRaisesRegex(RuntimeError, "302"):
            endpoints.list_models("openai", self.url + "/redirect")
        self.assertEqual(len(self.server.requests), 1)
        with patch.dict(os.environ, HTTP_PROXY="http://127.0.0.1:1", LOCALBENCH_API_KEY="key"):
            for backend in endpoints.DEFAULT_URLS:
                models = endpoints.list_models(backend, self.url + "/v1/")
                self.assertIn("local", models)
                self.assertEqual("model:cloud" in models, backend != "ollama-api")
                self.assertEqual(self.server.requests[-1][1], "Bearer key")
        with self.assertRaises(ValueError):
            endpoints.Client("ollama-api", "model:cloud")

    def test_stream_and_concurrency(self):
        with (
            endpoints.Client("lmstudio", "normal", url=self.url, concurrency=3) as client,
            ThreadPoolExecutor(3) as pool,
        ):
            results = list(pool.map(client.chat, [MESSAGES] * 6))
        self.assertEqual(len(results), 6)
        for result in results:
            self.assertTrue(result["streamed"])
            self.assertEqual(result["text"].strip(), "结果")
            self.assertEqual(result["completion_tokens"], 7)
            self.assertEqual(result["prompt_tokens"], 12)
            self.assertEqual(result["generation_tps"], 21.5)
            self.assertEqual(result["generation_source"], "server")
            self.assertLessEqual(result["ttft_s"], result["total_s"])

    def test_automatic_discovery_and_peer_never_read_the_api_key(self):
        with patch.dict(os.environ, LOCALBENCH_API_KEY="invalid for manual use"):
            self.assertIn("local", endpoints.list_models("lmstudio", self.url, anonymous=True))
            with endpoints.Client("openai", "m", url=self.url, anonymous=True) as client:
                client.chat(MESSAGES)
            self.assertEqual([r[1] for r in self.server.requests], [None, None])

    def test_experiment_settings_are_never_forwarded_to_shared_servers(self):
        for options in ({"kv_type": "f16"}, {"draft": "/tmp/example.gguf"}):
            with self.assertRaises(ValueError):
                endpoints.Client("llama.cpp", "model", url=self.url, **options)
        self.assertFalse(self.server.requests)

    def test_estimation_requires_visible_reasoning_free_boundaries(self):
        with endpoints.Client("openai", "estimate", url=self.url) as client:
            result = client.chat(MESSAGES)
            self.assertEqual(result["generation_source"], "estimated")
            self.assertGreater(result["generation_tps"], 0)
        with endpoints.Client("openai", "hidden", url=self.url) as client:
            self.assertIsNone(client.chat(MESSAGES)["generation_tps"])

    def test_image_tool_fragments(self):
        tools = [{"type": "function", "function": {"name": "calc"}}]
        image = {"type": "image_url", "image_url": {"url": "data:image/png;base64,YQ=="}}
        parts = [{"role": "user", "content": [image]}]
        with endpoints.Client("openai", "tools", url=self.url) as client:
            result = client.chat(parts, tools=tools)
            self.assertIsNone(result["ttft_s"])
            call = result["tool_calls"][0]
            self.assertEqual(call["function"], {"name": "calc", "arguments": '{"a":4}'})
            self.assertEqual(self.server.requests[-1][2]["tools"], tools)
            image["image_url"]["url"] = "https://example.invalid/a.jpg"
            with self.assertRaises(ValueError):
                client.chat(parts)

    def test_count(self):
        with endpoints.Client("omlx", "m", url=self.url) as client, self.assertRaises(NotImplementedError):
            client.count("test")
        with endpoints.Client("llama.cpp", "m", url=self.url) as client:
            self.assertEqual(client.count("test"), 3)
        self.assertEqual(
            self.server.requests[-1][2], {"content": "rendered", "add_special": True, "parse_special": True}
        )

    def test_no_disclosure_or_partial_replay(self):
        with endpoints.Client("openai", "error", url=self.url) as client:
            with self.assertRaises(RuntimeError) as caught:
                client.chat(MESSAGES)
            self.assertNotIn("sensitive", str(caught.exception))
        with (
            endpoints.Client("openai", "broken", url=self.url) as client,
            self.assertRaises(ConnectionError),
        ):
            client.chat(MESSAGES)
        self.assertEqual(len(self.server.requests), 2)

    def test_rejected_stream_fallback(self):
        with endpoints.Client("openai", "legacy", url=self.url) as client:
            result = client.chat(MESSAGES)
            self.assertFalse(result["streamed"])
            self.assertIsNone(result["ttft_s"])
            self.assertIsNone(result["generation_tps"])
            self.assertEqual(result["text"], "ok")
        self.assertEqual([r[2]["stream"] for r in self.server.requests], [True, False])

    def test_timeout_and_cancel(self):
        with (
            endpoints.Client("openai", "busy", url=self.url, timeout=0.15) as client,
            self.assertRaises(TimeoutError),
        ):
            client.chat(MESSAGES)
        self.server.busy.clear()
        with (
            endpoints.Client("openai", "busy", url=self.url, timeout=10) as client,
            ThreadPoolExecutor(1) as pool,
        ):
            task = pool.submit(client.chat, MESSAGES)
            self.assertTrue(self.server.busy.wait(1))
            client.cancel()
            with self.assertRaises(InterruptedError):
                task.result(timeout=1)


FAKE = r"""
import json, os, sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import TCPServer

def arg(name):
    return sys.argv[sys.argv.index(name)+1]

assert "--offline" in sys.argv and "--no-webui" in sys.argv and "--jinja" in sys.argv
assert arg("--host") == "127.0.0.1" and arg("--ctx-size") == "16384" and arg("--parallel") == "2"
assert "HTTP_PROXY" not in os.environ and "LOCALBENCH_API_KEY" not in os.environ
Path(arg("-m")).with_suffix(".pid").write_text(str(os.getpid()))
if arg("-ngl") == "0":
    assert arg("--device") == "none"
    print("load_tensors: offloaded 0/4 layers to GPU", file=sys.stderr)
elif arg("-ngl") == "all":
    print("load_tensors: offloaded 3/4 layers to GPU", file=sys.stderr)
if "--cache-type-k" in sys.argv:
    assert arg("--cache-type-k") == arg("--cache-type-v") == "q8_0"
    assert arg("--flash-attn") == "on" and arg("--verbosity") == "4"
    print("llama_context: flash_attn = enabled", file=sys.stderr)
    print("llama_kv_cache: size = 1.2 MiB (4 cells), K (q8_0): 0.6 MiB, V (q8_0): 0.6 MiB", file=sys.stderr)
if "--spec-type" in sys.argv:
    assert arg("--spec-type") == "draft-simple" and Path(arg("--spec-draft-model")).is_file()
    print("common_speculative_init_result: loading draft model", file=sys.stderr)
    print("llama_kv_cache: size = 2.4 MiB (4 cells), K (f16): 1.2 MiB, V (f16): 1.2 MiB", file=sys.stderr)
    print("adding speculative implementation 'draft-simple'", file=sys.stderr)
    print("speculative decoding context initialized", file=sys.stderr)
print("sensitive diagnostic", file=sys.stderr)
print("listening on http://127.0.0.1", file=sys.stderr)

class API(BaseHTTPRequestHandler):
    def do_GET(self):
        assert self.headers["Authorization"] == "Bearer " + os.environ["LLAMA_API_KEY"]
        self.send_response(200)
        self.end_headers()
        if self.path == "/props":
            self.wfile.write(b'{"default_generation_settings":{"n_ctx":8192}}')
        else:
            self.wfile.write(json.dumps({"data":[{"id":arg("--alias")}]}).encode())
    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.path == "/tokenize" or request["model"] == arg("--alias")
        self.send_response(200)
        self.end_headers()
        if self.path == "/apply-template":
            self.wfile.write(b'{"prompt":"rendered"}')
        elif self.path == "/tokenize":
            self.wfile.write(b'{"tokens":[1,2,3]}')
        elif "--spec-type" in sys.argv:
            self.wfile.write(b'{"choices":[{"message":{"content":"ok"}}],"timings":{"draft_n":8,"draft_n_accepted":5}}')
        else:
            self.wfile.write(b'{"choices":[{"message":{"content":"ok"}}],"usage":{"prompt_tokens":3}}')
TCPServer(("127.0.0.1", int(arg("--port"))), API).serve_forever()
"""


class ManagedGGUF(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        server = Path(folder.name) / "llama-server"
        server.write_text("#!" + sys.executable + "\n" + FAKE)
        server.chmod(0o700)
        self.model = Path(folder.name) / "tiny model.gguf"

        def field(s):
            return struct.pack("<Q", len(s)) + s.encode()

        self.blob = (
            b"GGUF"
            + struct.pack("<IQQ", 3, 1, 6)
            + field("general.architecture")
            + struct.pack("<I", 8)
            + field("llama")
            + field("general.file_type")
            + struct.pack("<II", 4, 15)
            + field("llama.context_length")
            + struct.pack("<II", 4, 8192)
            + field("llama.block_count")
            + struct.pack("<II", 4, 3)
            + field("llama.embedding_length")
            + struct.pack("<II", 4, 128)
            + field("llama.attention.head_count")
            + struct.pack("<II", 4, 4)
            + b"weights"
        )
        self.model.write_bytes(self.blob)
        env = patch.dict(
            os.environ,
            LOCALBENCH_LLAMA_SERVER=str(server),
            LOCALBENCH_GGUF_PATH=folder.name,
            LOCALBENCH_API_KEY="secret",
        )
        env.start()
        self.addCleanup(env.stop)

    def test_discovery_and_missing_or_malformed_gguf(self):
        self.assertEqual(endpoints.list_models("gguf"), [str(self.model)])
        with self.assertRaises(ValueError):
            endpoints.Client("gguf", "relative.gguf")
        self.model.write_bytes(b"not a model")
        with self.assertRaises(ValueError), endpoints.Client("gguf", str(self.model)):
            self.fail("invalid GGUF started")

    def test_preflight_and_owned_shutdown(self):
        with (
            patch("localbench.lab_local.gguf_preflight", return_value=({}, {}, {})) as check,
            patch("localbench.capacity.Monitor"),
            endpoints.Client("gguf", str(self.model), concurrency=2, timeout=3) as client,
        ):
            pid = int(self.model.with_suffix(".pid").read_text())
            self.assertTrue(psutil.pid_exists(pid))
            self.assertEqual(client.identity["digest"], hashlib.sha256(self.blob).hexdigest())
            self.assertEqual(client.identity["quantization"], "Q4_K_M")
            self.assertEqual(client.identity["bits"], 4)
            self.assertEqual(check.call_args.kwargs["metadata"]["general.architecture"], "llama")
            self.assertEqual(check.call_args.kwargs["weights"], len(self.blob))
            self.assertEqual(client.count("prompt"), 3)
            reply = client.chat(MESSAGES)
            self.assertEqual(reply["text"], "ok")
            self.assertIs(reply["truncated"], False)
            self.assertEqual(reply["context"], 8192)
            self.assertNotIn("secret", str(client.identity))
        self.assertFalse(psutil.pid_exists(pid))

    def test_placement_evidence_and_stored_shape(self):
        header = self.blob.removesuffix(b"weights")
        tensor = struct.pack("<Q", 1) + b"w" + struct.pack("<IQQIQ", 2, 16, 64, 0, 0)
        self.model.write_bytes(header + tensor + bytes(4096))
        for placement, verified in (("cpu", True), ("gpu", False)):
            client = endpoints.Client("gguf", str(self.model), concurrency=2, timeout=3)
            client.offload = placement
            with (
                patch("localbench.lab_local.gguf_preflight", return_value=({}, {}, {})),
                patch("localbench.capacity.Monitor"),
                client,
            ):
                self.assertEqual(client.identity["parameters"], 1024)
                self.assertEqual(client.identity["offload"], placement)
                self.assertIs(client.identity["offload_verified"], verified)

    def test_variant_activation_and_draft_accounting(self):
        draft = self.model.with_name("draft.gguf")
        draft.write_bytes(self.blob + b"more weights")
        base = {
            "physical": 16 << 30,
            "available": 10 << 30,
            "swap": 0,
            "pressure": "normal",
            "stable": True,
        }
        with (
            patch("localbench.capacity.baseline", return_value=base),
            patch("localbench.capacity.Monitor"),
            endpoints.Client(
                "gguf", str(self.model), concurrency=2, timeout=3, kv_type="q8_0", draft=str(draft)
            ) as client,
        ):
            identity = client.identity
            self.assertEqual(identity["kv_type"], identity["kv_active"])
            self.assertEqual(identity["kv_active"], "q8_0")
            self.assertTrue(identity["flash_attention"])
            self.assertTrue(identity["draft_active"])
            self.assertEqual(identity["draft"], "draft.gguf")
            self.assertEqual(identity["draft_digest"], hashlib.sha256(draft.read_bytes()).hexdigest())
            self.assertNotIn("sensitive", json.dumps(identity))
            self.assertNotIn(str(self.model.parent), json.dumps(identity))
            values = 2 * 8192 * 3 * 128 * 2
            self.assertEqual(identity["kv_estimate_bytes"], values // 32 * 34)
            self.assertEqual(identity["draft_kv_estimate_bytes"], values * 2)
            self.assertEqual(identity["preflight"]["kv_bytes"], 2 * values * 2)
            self.assertFalse(identity["preflight"]["kv_verified"])
            self.assertEqual(identity["preflight"]["weights"], len(self.blob) + draft.stat().st_size)
            result = client.chat(MESSAGES)
            self.assertEqual(result["draft_tokens"], 8)
            self.assertEqual(result["accepted_tokens"], 5)
            self.assertEqual(result["draft_acceptance"], 5 / 8)

    def test_unsafe_variant_rejected_before_launch(self):
        for options in ({"draft": "relative.gguf"}, {"kv_type": "invalid"}):
            with self.assertRaises(ValueError):
                endpoints.Client("gguf", str(self.model), **options)
        base = {"physical": 16 << 30, "available": 1 << 30, "swap": 0, "pressure": "normal", "stable": True}
        with (
            patch("localbench.capacity.baseline", return_value=base),
            self.assertRaises(RuntimeError),
            endpoints.Client("gguf", str(self.model), draft=str(self.model)),
        ):
            self.fail("unsafe model started")
        self.assertFalse(self.model.with_suffix(".pid").exists())
