"""One foreground queue for a reproducible checkup and bounded, supervised probes."""
from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, adapters, capacity, endpoints, lab, lab_local, lab_models, suites, tasks, telemetry
from . import checkup_protocol as spec

TIERS = (8192, 16384, 32768, 65536, 131072)


def register(command):
    parser = command("checkup", "本机 AI 体检 / Supervised local AI checkup")
    parser.add_argument("--backend", choices=spec.BACKENDS)
    parser.add_argument("--model", help="Local tag, GGUF file or MLX directory")
    parser.add_argument("--reference", help="Require this exact SHA-256 before the benchmark")
    parser.add_argument("--probe-context", action="store_true", help="Step up only after verified lower tiers")
    parser.add_argument("--context", type=int, default=32768, choices=TIERS, help="Context probe ceiling")
    parser.add_argument("--probe-models", action="store_true", help="Probe locally installed models in size order")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--events", action="store_true", help="Stream JSONL progress, read with checkup-show")
    command("checkup-show", "查看体检 / Inspect a checkup").add_argument("run")
    command("checkup-history", "体检历史 / Local checkup history")
    command("checkup-protocol", "标准测试协议 / Show scoring and task fingerprints")


def _identity(config):
    result = {k: config.get(k) for k in (
        "backend", "managed", "bits", "engine", "format", "weights", "max_context",
        "version", "mlx_version", "manifest_digest", "binary_digest", "template", "tokenizer", "cache_policy", "context", "concurrency"
    )}
    result["digest"] = spec.digest(config.get("digest"))
    quant = config.get("quantization")
    result["quantization"] = quant if isinstance(quant, str) else (
        str(result["bits"]) + "-bit" if result["bits"] else None)
    return result


def _inventory(args, stop):
    """Inspect only local artifacts. Never auto-select an endpoint or a demo."""
    selected = None
    if args.model or args.backend:
        if not args.model or not args.backend:
            raise ValueError("--backend and --model are required together")
        selected = args.backend, lab_models.select(args.backend, [args.model], None, False)[0]
    candidates = [selected] if selected else []
    if not selected or args.probe_models:
        candidates += [("gguf", m) for m in lab_models.discover("gguf")]
        candidates += [(i["backend"], i["name"]) for i in adapters.discover()]
    models, invalid = [], 0
    for backend, model in dict.fromkeys(candidates):
        if stop.is_set():
            raise InterruptedError()
        try:
            if backend == "gguf":
                endpoints._llama_server()
                _, weights, digest = endpoints._inspect(endpoints._shards(Path(model)), stop)
            else:
                meta = adapters.inspect_model(model)
                if (meta.get("backend") != backend or meta.get("managed") is not True
                        or meta.get("errors")):
                    raise ValueError("Unsupported local model")
                weights, digest = meta["weights"], meta["digest"]
            if not spec.digest(digest) or type(weights) is not int or weights <= 0:
                raise ValueError("Missing model fingerprint or weight size")
            models.append(dict(backend=backend, model=model, weights=weights, digest=spec.digest(digest),
                               selected=(backend, model) == selected))
        except (OSError, ValueError, KeyError):
            if (backend, model) == selected:
                raise ValueError("Cannot inspect the selected local model and runtime") from None
            invalid += 1
    models.sort(key=lambda m: (m["weights"], m["backend"], m["digest"]))
    reference = spec.digest(args.reference)
    if args.reference is not None and not reference:
        raise ValueError("--reference expects a SHA-256 digest")
    primary = next((m for m in models if (not selected or m["selected"])
                    and (not reference or reference == m["digest"])), None)
    if not primary and reference:
        raise ValueError("No matching local reference artifact")
    return primary, models, invalid


def _completion(client, prompt, limit=spec.OUTPUT):
    return client.chat([{"role": "user", "content": prompt}], max_tokens=limit, seed=spec.SEED)


def _ready(memory):
    return (memory.get("samples", 0) > 0 and not memory.get("pressure_stop")
            and memory.get("swap_growth") == 0)


def _summary(data):
    spec.evaluate(data)
    confirmed = [row for row in data["contexts"] if row["status"] == "verified"]
    data["verified_context"] = max((row["context"] for row in confirmed), default=None)
    data["largest_model"] = max((row for row in data["models"] if row["status"] == "verified"),
                                key=lambda row: row["weights"], default=None)
    data["recommendation"] = None
    if data["verified_context"] and data["released"] and data["status"] == "completed":
        data["recommendation"] = dict(model=data["model"], weights=data["identity"]["weights"],
                                      quantization=data["identity"]["quantization"],
                                      context=data["verified_context"], source="local")
    scores = [s for s in data["scores"] if s["value"] is not None]
    issues = []
    if data["status"] != "completed":
        issues.append(data["status"])
    if data.get("failure") in ("memory", "thermal"):
        issues.append(data["failure"])
    if data["memory"].get("pressure_stop") or data["memory"].get("swap_growth"):
        issues.append("memory")
    if data["telemetry"].get("throttled"):
        issues.append("thermal")
    if data["contexts"] and data["contexts"][-1]["status"] != "verified":
        issues.append("context_" + data["contexts"][-1]["status"])
    if scores:
        weakest = min(scores, key=lambda s: s["value"])
        if weakest["value"] < 100:
            issues.append(weakest["axis"])
    data["bottlenecks"] = list(dict.fromkeys(issues))
    data["missing"] = [s["axis"] for s in data["scores"] if s["value"] is None]
    data["regressions"], data["previous"] = [], None
    return data


class Runner:
    def __init__(self, progress=None):
        self.progress = progress or (lambda phase, **kw: None)
        self.stop = threading.Event()
        self.active = None

    def interrupt(self, *_):
        self.stop.set()
        if self.active:
            threading.Thread(target=self.active.cancel, daemon=True).start()

    def checkpoint(self):
        if self.stop.is_set():
            raise InterruptedError()
        if self.active and self.active.identity.get("memory", {}).get("pressure_stop"):
            raise RuntimeError("Pressure stop")

    @contextlib.contextmanager
    def session(self, artifact, context, prior=0):
        self.checkpoint()
        if telemetry.snapshot().get("thermal_state") in ("serious", "critical"):
            raise RuntimeError("Thermal pressure")
        backend, model = artifact["backend"], artifact["model"]
        cls = endpoints.Client if backend == "gguf" else lab_local.Client
        self.active = cls(backend, model, context=context, concurrency=1, timeout=180)
        self.active.verified_context = prior
        self.active.expected_digest = artifact["digest"]
        self.active.sampling = dict(temperature=0.0, top_p=1.0, top_k=0, think=False)
        try:
            self.checkpoint()
            with self.active as client:
                self.checkpoint()
                if (client.identity.get("managed") is not True
                        or spec.digest(client.identity.get("digest")) != artifact["digest"]
                        or client.identity.get("weights") != artifact["weights"]):
                    raise RuntimeError("Artifact changed")
                yield client
                self.checkpoint()
        finally:
            self.active = None

    def _performance(self, client, data):
        prompts = [lab._prompt(spec.INPUT, spec.SEED+i, client.count) for i in range(spec.REPEATS)]
        _completion(client, "Count from one to ten.", 16)
        with telemetry.Monitor() as meter:
            for prompt, expected in prompts:
                self.checkpoint()
                reply = _completion(client, prompt)
                row = {k: reply.get(k) for k in (
                    "generation_tps", "generation_source", "ttft_s", "total_s", "prompt_tokens",
                    "completion_tokens", "context", "truncated", "cache_hits", "finish_reason")}
                row.update(digest=spec.fingerprint(prompt), expected=expected,
                           visible=bool((reply.get("text") or "").strip()))
                data["samples"].append(row)
                self.progress("inference", completed=len(data["samples"]), total=spec.REPEATS)
        counts = [s["completion_tokens"] for s in data["samples"]]
        summary = meter.summary(sum(counts) if all(type(x) is int and x > 0 for x in counts) else None)
        summary.pop("samples", None)
        data["telemetry"] = summary

    def _questions(self, client, data, axis):
        if axis == "agent" and client.identity["backend"] != "gguf":
            return
        self.progress(axis)
        for case in spec.cases(axis):
            self.checkpoint()
            try:
                result = tasks.evaluate(case, client.chat, max_tokens=spec.OUTPUT, seed=spec.SEED)
            except (NotImplementedError, endpoints._HTTPError) as exc:
                if axis == "agent" and getattr(exc, "status", 400) in (400, 422, 501):
                    return
                raise
            data[axis].append(dict(id=case["id"], digest=case["digest"], status=result["status"],
                                   reason=result["reason"]))

    def _long(self, client, context, row):
        self.progress("long_context", context=context)
        for key in spec.LONG:
            self.checkpoint()
            try:
                query = suites.question(key, spec.SEED, context, client.count)
            except NotImplementedError:
                row["status"] = "unverified"
                return
            reply = _completion(client, query["prompt"])
            final = dict(prompt_eval_count=reply.get("prompt_tokens"), context=reply.get("context"),
                         max_context=client.identity.get("max_context"), truncated=reply.get("truncated"))
            length = suites.verify_length(query, final, context)
            status = suites.grade(query, reply["text"])["status"]
            row["cases"].append(dict(id=key, digest=query["digest"], expected=query["input_tokens"],
                                     status=status, length=length, **final))
            if length != "verified":
                row["status"] = "unverified"
                return
        row["status"] = "verified" if all(c["status"] == "pass" for c in row["cases"]) else "wrong_answer"

    def _tier(self, model, context, data, prior):
        self.progress("preflight", context=context)
        row = dict(context=context, cases=[], status="blocked")
        data["contexts"].append(row)
        with self.session(model, context, prior) as client:
            row["status"] = "incomplete"
            if not prior:
                data["memory"] = client.identity["memory"]
                self._performance(client, data)
                self._questions(client, data, "quality")
            self._long(client, context, row)
            if not prior:
                self._questions(client, data, "agent")
                data["identity"] = _identity(client.identity)
            row["memory"] = client.identity["memory"]
        if not _ready(row["memory"]):
            row["status"] = "memory_unverified"
        if not prior:
            data["released"] = True
            data["status"] = "completed"

    def _scale(self, models, primary, data):
        for model in models:
            self.checkpoint()
            if model["digest"] == primary["digest"] and model["backend"] == primary["backend"]:
                continue
            row = dict(model=lab_models.label(model["backend"], model["model"]), backend=model["backend"],
                       digest=model["digest"], weights=model["weights"], status="blocked", context=spec.WINDOW)
            self.progress("model", model=row["model"])
            data["models"].append(row)
            with self.session(model, spec.WINDOW) as client:
                reply = _completion(client, "Count the integers from one to twenty.", 64)
                row["memory"] = client.identity["memory"]
                row["quantization"] = _identity(client.identity)["quantization"]
                row["completion_tokens"] = reply.get("completion_tokens")
            valid = (bool(reply.get("text", "").strip()) and spec.positive(row["completion_tokens"])
                     and _ready(row["memory"]))
            row["status"] = "verified" if valid else "unverified"
            if not valid:
                return

    def run(self, args):
        host = capacity.device()
        data = dict(run=uuid.uuid4().hex, created=datetime.now(timezone.utc).isoformat(),
                    chip=host["chip"], os=host["os"], physical=host["physical"], version=__version__,
                    source="local", synthetic=False, protocol=spec.protocol(), identity={}, model=None,
                    status="blocked", samples=[], contexts=[], models=[], quality=[], agent=[],
                    memory={}, telemetry={}, released=False, probe_context=args.probe_context,
                    probe_models=args.probe_models, ceiling=args.context)
        try:
            self.progress("inventory", run=data["run"])
            primary, models, data["skipped"] = _inventory(args, self.stop)
            self.checkpoint()
            if not primary:
                data["status"] = "no_models"
                return _summary(data)
            data["model"] = lab_models.label(primary["backend"], primary["model"])
            data["reference"] = primary["digest"]
            self._tier(primary, spec.WINDOW, data, 0)
            row = data["contexts"][0]
            viable = _ready(data["memory"]) and all(
                r["visible"] and spec.positive(r["completion_tokens"]) for r in data["samples"])
            data["models"].append(dict(model=data["model"], backend=primary["backend"], context=spec.WINDOW,
                                       weights=primary["weights"], digest=primary["digest"],
                                       quantization=data["identity"]["quantization"],
                                       status="verified" if viable else "unverified"))
            if viable and args.probe_models:
                self._scale(models, primary, data)
                if data["models"][-1]["status"] != "verified":
                    return _summary(data)
            if viable and args.probe_context:
                for context in TIERS[1:]:
                    if row["status"] != "verified" or context > args.context:
                        break
                    self._tier(primary, context, data, row["context"])
                    row = data["contexts"][-1]
            self.checkpoint()
        except lab.ERRORS as exc:
            if isinstance(exc, ValueError) and not data["contexts"]:
                raise
            # Do not persist paths, raw runtime messages or model output.
            data["failure"] = type(exc).__name__
            if str(exc).startswith("本机容量预检未通过"):
                data["failure"] = "memory"
            elif str(exc) == "Thermal pressure":
                data["failure"] = "thermal"
            if self.stop.is_set():
                data["status"] = "stopped"
            elif data["status"] == "completed":
                data["probe_stopped"] = True
            if data["contexts"] and data["contexts"][-1]["status"] == "verified":
                if data["contexts"][-1]["context"] != spec.WINDOW or not data["released"]:
                    data["contexts"][-1]["status"] = "release_unverified"
        return _summary(data)


def _db(home):
    db = sqlite3.connect(home / "checkups.sqlite3")
    db.execute("CREATE TABLE IF NOT EXISTS reports(run TEXT PRIMARY KEY, cohort TEXT, status TEXT, data TEXT)")
    db.execute("CREATE INDEX IF NOT EXISTS previous ON reports(cohort,status)")
    return db


def record(db, data):
    last = db.execute("SELECT data FROM reports WHERE cohort=? AND status='completed' ORDER BY rowid DESC LIMIT 1",
                      (data["cohort"],)).fetchone()
    if last and data["status"] == "completed":
        prior = json.loads(last[0])
        data["regressions"] = spec.regressions(data, prior)
        data["previous"] = prior["run"]
    db.execute("INSERT INTO reports VALUES (?,?,?,?)", (data["run"], data["cohort"], data["status"],
                                                       json.dumps(data, allow_nan=False)))
    db.commit()


def dispatch(args, home):
    from .cli import encode, exclusive, save, signals

    if args.command == "checkup-protocol":
        print(encode(spec.protocol(), args.json))
        return 0
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    with contextlib.closing(_db(home)) as db:
        if args.command == "checkup":
            def progress(phase, **kwargs):
                if args.events:
                    print(encode(dict(event="checkup", phase=phase, **kwargs), True), flush=True)

            runner = Runner(progress)
            with exclusive(home), signals(runner):
                result = runner.run(args)
                record(db, result)
            if args.out:
                save(args.out, encode(result))
            if args.events:
                print(encode(dict(event="session_end", run=result["run"], status=result["status"]), True))
                return 0
        elif args.command == "checkup-history":
            fields = ("run", "created", "model", "chip", "status", "grade", "overall", "verified_context")
            result = []
            for (payload,) in db.execute("SELECT data FROM reports ORDER BY rowid DESC"):
                row = json.loads(payload)
                result.append({k: row[k] for k in fields})
        else:
            row = db.execute("SELECT data FROM reports WHERE run=?", (args.run,)).fetchone()
            if not row:
                raise ValueError("Unknown checkup")
            result = json.loads(row[0])
    print(encode(result, args.json))
    return 0
