"""Integration checks for the relocated app. No downloaded weights or API credentials."""
import json
import math
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
import time


def fixture():
    """Create an untrained one-layer GGUF with a byte vocabulary and zero weights."""
    def u32(n):
        return struct.pack("<I", n)

    def u64(n):
        return struct.pack("<Q", n)

    def string(s):
        data = s.encode()
        return u64(len(data)) + data

    def encode(value):
        if isinstance(value, str):
            return u32(8) + string(value)
        if isinstance(value, int):
            return u32(4) + u32(value)
        if isinstance(value, float):
            return u32(6) + struct.pack("<f", value)
        kind, items = value
        pack = {8: string, 5: u32, 6: lambda v: struct.pack("<f", v)}[kind]
        return u32(9) + u32(kind) + u64(len(items)) + b"".join(map(pack, items))

    words = (["<unk>", "<s>", "</s>"] + [f"<0x{i:02X}>" for i in range(256)]
             + ["▁"] + [chr(i) for i in range(33, 127)])
    vocab = len(words)
    metadata = {
        "general.architecture": "llama", "general.name": "localbench-smoke", "general.file_type": 0,
        "llama.embedding_length": 32, "llama.block_count": 1, "llama.context_length": 8192,
        "llama.feed_forward_length": 64, "llama.attention.head_count": 1,
        "llama.attention.head_count_kv": 1, "llama.rope.dimension_count": 32,
        "llama.attention.layer_norm_rms_epsilon": 1e-5, "tokenizer.ggml.model": "llama",
        "tokenizer.ggml.tokens": (8, words),
        "tokenizer.ggml.token_type": (5, [2, 3, 3] + [6] * 256 + [1] * (vocab - 259)),
        "tokenizer.ggml.scores": (6, [0.] * vocab), "tokenizer.ggml.bos_token_id": 1,
        "tokenizer.ggml.eos_token_id": 2,
        "tokenizer.chat_template": "{% for message in messages %}{{message.content}}{% endfor %}",
    }
    tensors = {
        "token_embd": (32, vocab), "output_norm": (32,), "output": (32, vocab),
        "blk.0.attn_norm": (32,), "blk.0.attn_q": (32, 32), "blk.0.attn_k": (32, 32),
        "blk.0.attn_v": (32, 32), "blk.0.attn_output": (32, 32), "blk.0.ffn_norm": (32,),
        "blk.0.ffn_gate": (32, 64), "blk.0.ffn_down": (64, 32), "blk.0.ffn_up": (32, 64),
    }
    header = b"GGUF" + u32(3) + u64(len(tensors)) + u64(len(metadata))
    header += b"".join(string(k) + encode(v) for k, v in metadata.items())
    offset = 0
    for name, shape in tensors.items():
        header += string(name + ".weight") + u32(len(shape)) + b"".join(map(u64, shape)) + u32(0) + u64(offset)
        offset += 4 * math.prod(shape)
    return header + bytes(-len(header) % 32 + offset)


def exercise(cli, server):
    with tempfile.TemporaryDirectory() as directory:
        model = Path(directory) / "generated fixture.gguf"
        model.write_bytes(fixture())
        env = dict(os.environ, LOCALBENCH_HOME=directory)
        with socket.socket() as reserve:
            reserve.bind(("127.0.0.1", 0))
            port = reserve.getsockname()[1]
        base = f"http://127.0.0.1:{port}/v1"
        args = [server, "-m", model, "--alias", "fixture", "--host", "127.0.0.1", "--port", str(port),
                "--offline", "--no-webui", "--no-cache-prompt", "--parallel", "2", "-c", "2048",
                "-ngl", "0", "-t", "2"]
        with subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as service:
            try:
                for _ in range(120):
                    if service.poll() is not None:
                        raise RuntimeError("The packaged llama-server exited before serving the fixture")
                    with socket.socket() as test:
                        if test.connect_ex(("127.0.0.1", port)) == 0:
                            break
                    time.sleep(.25)
                else:
                    raise TimeoutError("The packaged server did not listen")
                request = [cli, "lab", "--backend", "llama.cpp", "--url", base, "--model", "fixture",
                           "--suite", "performance", "--suite", "stress", "--concurrency", "2",
                           "--repeat", "2", "--warmup", "1", "--context", "1024", "--input-tokens", "128",
                           "--output-tokens", "6", "--json"]
                # Server binds the socket before it loads the model.
                for _ in range(40):
                    probe = subprocess.run([cli, "lab-models", "--backend", "llama.cpp", "--url", base, "--json"],
                                           capture_output=True, env=env, timeout=15)
                    if probe.returncode == 0 and "fixture" in json.loads(probe.stdout):
                        break
                    time.sleep(.25)
                else:
                    raise RuntimeError("Local model discovery failed")
                test = subprocess.run(request, capture_output=True, env=env, timeout=60)
                if test.returncode:
                    raise RuntimeError(test.stdout.decode()[-1024:] + test.stderr.decode()[-512:])
                events = [json.loads(line) for line in test.stdout.splitlines()]
                assert any(e["event"] == "lab_telemetry" for e in events)
                run = events[-1]["run"]
                report = json.loads(subprocess.check_output([cli, "lab-show", run, "--json"], env=env, timeout=15))
                assert [r["count"] for r in report["rows"]] == [2, 4]
                for row in report["rows"]:
                    assert row["telemetry"]["samples"][0]["memory_total_bytes"] > 0
                    assert row["metrics"]["completion_tokens"]["mean"] > 0 and not row["errors"]
                print("Installed CLI completed six measured requests using packaged llama-server and generated GGUF")
            finally:
                service.terminate()
                try:
                    service.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    service.kill()


if __name__ == "__main__":
    contents = Path(sys.argv[1]).resolve(strict=True) / "Contents"
    exercise(contents / "MacOS/localbench", contents / "Resources/llama/llama-server")
