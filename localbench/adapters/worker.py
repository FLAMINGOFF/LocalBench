"""MLX worker entry point. Protocol lives on an inherited private socket."""

import json
import socket
import sys
import time
from pathlib import Path


def encode(tokenizer, text, think):
    if tokenizer.has_chat_template:
        return tokenizer.apply_chat_template(
            [{"role": "user", "content": text}], tokenize=True,
            add_generation_prompt=True, enable_thinking=think,
        )
    return tokenizer.encode(text)


def channels(stream, tokenizer, reasoning):
    """Separate reasoning using token IDs, including split control sequences."""
    begin = tuple(tokenizer.think_start_tokens or ())
    end = tuple(tokenizer.think_end_tokens or ())
    pending = []
    for result in stream:
        pending.append(result)
        marker = end if reasoning else begin
        while pending:
            ids = tuple(item.token for item in pending)
            if marker and marker[:len(ids)] == ids:
                if len(ids) == len(marker):
                    for item in pending:
                        yield True, item
                    pending.clear()
                    reasoning = not reasoning
                break
            yield reasoning, pending.pop(0)
    for item in pending:
        yield reasoning, item


def run(sock, path):
    def emit(**fields):
        sock.sendall((json.dumps(fields, ensure_ascii=False, allow_nan=False) + "\n").encode())

    try:
        importing = time.monotonic_ns()
        import mlx.core as mx
        from mlx_lm import load, stream_generate
        from mlx_lm.sample_utils import make_sampler

        loading = time.monotonic_ns()
        mx.reset_peak_memory()
        model, tokenizer = load(
            path, trust_remote_code=False,
            tokenizer_config={"trust_remote_code": False, "local_files_only": True},
        )
        emit(type="ready", import_ns=loading - importing,
             load_ns=time.monotonic_ns() - loading, load_peak_memory=mx.get_peak_memory(),
             chat_template=bool(tokenizer.has_chat_template))
        for line in sock.makefile("rb"):
            request = json.loads(line)
            opt = request.get("options", {})
            tokens = encode(tokenizer, request["text"], opt.get("think", False))
            if request["command"] == "count":
                emit(type="count", count=len(tokens))
                continue
            if len(tokens) + opt["max_tokens"] > opt["context"]:
                emit(type="error", code="输入超出已锁定窗口")
                continue
            mx.random.seed(opt["seed"] & 0xFFFFFFFF)
            sampler = make_sampler(temp=opt["temperature"], top_p=opt.get("top_p", 1.0),
                                   top_k=opt.get("top_k", 0))
            # Some templates emit the opening reasoning marker in the prompt.
            reasoning = tokenizer.has_thinking and (
                tokenizer.rfind_think_start(tokens) > tokenizer.rfind_think_end(tokens))
            has_thought = reasoning
            thought_count = 0
            aligned = all(len(ids or ()) <= 1 for ids in
                          (tokenizer.think_start_tokens, tokenizer.think_end_tokens))
            separable = True
            mx.reset_peak_memory()
            # A new MLX cache is constructed by stream_generate on every call.
            stream = stream_generate(
                model, tokenizer, prompt=tokens, max_tokens=opt["max_tokens"],
                sampler=sampler, prefill_step_size=opt["prefill_step_size"],
                prompt_progress_callback=lambda processed, total: emit(
                    type="progress", processed=processed, total=total),
            )
            for reasoning, result in channels(stream, tokenizer, reasoning):
                if reasoning:
                    thought_count += 1
                    has_thought = True
                elif "<think>" in result.text or "<|channel|>" in result.text:
                    separable = False
                emit(type="thinking" if reasoning else "text", text=result.text, token_aligned=aligned)
            emit(
                type="done", prompt_eval_count=result.prompt_tokens,
                eval_count=result.generation_tokens, cache_hits=0,
                prompt_tps=result.prompt_tps, prompt_includes_first=True,
                generation_tps=result.generation_tps, peak_memory=mx.get_peak_memory(),
                done_reason=result.finish_reason, thinking_tokens=thought_count,
                context=opt["context"], truncated=result.prompt_tokens != len(tokens),
                prefill_step_size=opt["prefill_step_size"], token_aligned=aligned,
                text_separable=separable,
                think=has_thought, engine="mlx",
            )
    except Exception as exc:
        # Never send a traceback, prompt or generated text as an error.
        emit(type="error", code=type(exc).__name__)


if __name__ == "__main__":
    with socket.socket(fileno=int(sys.argv[1])) as connection:
        run(connection, Path(sys.argv[2]))
