"""One foreground queue for a reproducible checkup and bounded, supervised probes."""
from __future__ import annotations

import contextlib
import json
import sqlite3
import statistics
import struct
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, adapters, capacity, endpoints, lab, lab_local, lab_models, suites, tasks, telemetry
from . import checkup_reference
from . import checkup_hardware as hardware
from . import checkup_protocol as spec

TIERS = (8192, 16384, 32768, 65536, 131072)


def register(command):
    parser = command("checkup", "本机 AI 体检 / Supervised local AI checkup")
    parser.add_argument("--mode", choices=spec.MODES, default="standard")
    parser.add_argument("--hardware", action="store_true", help="Include CPU, GPU, memory and power tests")
    parser.add_argument("--hardware-only", action="store_true", help="Run hardware measurements without a local model")
    parser.add_argument("--devices", action="store_true", help="Compare verified CPU and GPU offload with the same GGUF")
    parser.add_argument("--agent-mode", choices=("auto", "native", "portable"), default="auto")
    parser.add_argument("--compare", type=Path, help="Compare against a local report without importing it")
    parser.add_argument("--backend", choices=spec.BACKENDS)
    parser.add_argument("--model", help="Local tag, GGUF file or MLX directory")
    parser.add_argument("--standard-reference", action="store_true", help="Use the fixed local Qwen GGUF profile")
    parser.add_argument("--ane", action="store_true", help="Request Core ML CPU + Neural Engine (no placement claim)")
    parser.add_argument("--explore", action="store_true", help="Probe context ladders on installed models")
    parser.add_argument("--reference", help="Require this exact SHA-256 before the benchmark")
    parser.add_argument("--probe-context", action="store_true", help="Step up only after verified lower tiers")
    parser.add_argument("--context", type=int, choices=TIERS, help="Context probe ceiling (exploration defaults to 131072)")
    parser.add_argument("--probe-models", action="store_true", help="Probe locally installed models in size order")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--events", action="store_true", help="Stream JSONL progress, read with checkup-show")
    command("checkup-show", "查看体检 / Inspect a checkup").add_argument("run")
    command("checkup-history", "体检历史 / Local checkup history")
    profile = command("checkup-protocol", "标准测试协议 / Show scoring and task fingerprints")
    profile.add_argument("--mode", choices=spec.MODES, default="standard")
    profile.add_argument("--agent-mode", choices=("native", "portable"))
    profile.add_argument("--standard-reference", action="store_true", help="Show the immutable language model reference")
    profile.add_argument("--hardware", action="store_true")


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
    reference = spec.digest(args.reference)
    if args.reference is not None and not reference:
        raise ValueError("--reference expects a SHA-256 digest")
    if args.devices and selected and selected[0] != "gguf":
        raise ValueError("--devices requires a managed GGUF")
    candidates = [selected] if selected else []
    if not selected or args.probe_models:
        candidates += [("gguf", m) for m in lab_models.discover("gguf")]
        candidates += [(i["backend"], i["name"]) for i in adapters.discover()]
    models, invalid = [], 0
    for backend, model in dict.fromkeys(candidates):
        if stop.is_set():
            raise InterruptedError()
        try:
            # Discovery reads headers and file sizes only. The managed runner
            # hashes every selected artifact before actual loading.
            digest = reference if selected == (backend, model) else None
            limit = None
            if backend == "gguf":
                endpoints._llama_server()
                shards = endpoints._shards(Path(model))
                if not shards:
                    raise ValueError("Missing reference shards")
                with shards[0].open("rb") as stream:
                    header = endpoints._gguf_metadata(stream)
                    limit = header.get(f"{header.get('general.architecture')}.context_length")
                weights = sum(p.stat().st_size for p in shards)
            elif backend == "mlx":
                from .adapters import mlx
                root = Path(model)
                shards, _ = mlx._files(root)
                if not mlx._version("mlx-lm") or not (root / "tokenizer_config.json").is_file():
                    raise ValueError("MLX runtime unavailable")
                config = mlx._read(root / "config.json")
                text = config.get("text_config")
                limit = (text if isinstance(text, dict) else config).get("max_position_embeddings")
                weights = sum((root / name).stat().st_size for name in shards)
            else:
                meta = adapters.inspect_model(model)
                if (meta.get("backend") != backend or meta.get("managed") is not True
                        or meta.get("errors")):
                    raise ValueError("Unsupported local model")
                weights, digest = meta["weights"], meta["digest"]
                limit = meta.get("max_context")
            # Do not let a tiny model with a known 2K or 4K native window
            # shadow every 8K-capable candidate during automatic selection.
            if type(limit) is int and 0 < limit < spec.WINDOW and selected != (backend, model):
                invalid += 1
                continue
            if (digest is not None and not spec.digest(digest)) or type(weights) is not int or weights <= 0:
                raise ValueError("Missing model fingerprint or weight size")
            models.append(dict(backend=backend, model=model, weights=weights, digest=spec.digest(digest),
                               selected=(backend, model) == selected))
        except (OSError, ValueError, KeyError, struct.error):
            if (backend, model) == selected:
                raise ValueError("Cannot inspect the selected local reference model and runtime") from None
            invalid += 1
    models.sort(key=lambda m: (m["weights"], m["backend"], m["model"]))
    primary = None
    for model in models:
        if (selected and not model["selected"]) or (args.devices and model["backend"] != "gguf"):
            continue
        if reference and not selected and model["digest"] is None:
            # Only a search by digest without a model name needs a full scan.
            if model["backend"] == "gguf":
                _, _, model["digest"] = endpoints._inspect(endpoints._shards(Path(model["model"])), stop)
            else:
                model["digest"] = adapters.inspect_model(model["model"])["digest"]
        if not reference or model["digest"] == reference:
            primary = model
            break
    if not primary and reference:
        raise ValueError("No matching local reference artifact")
    return primary, models, invalid


def _completion(client, prompt, limit=spec.OUTPUT):
    return client.chat([{"role": "user", "content": prompt}], max_tokens=limit, seed=spec.SEED)


def _ready(memory):
    return (memory.get("samples", 0) > 0 and not memory.get("pressure_stop")
            and memory.get("swap_growth") == 0)


def _ladder(ceiling, native):
    # Include the actual per-model endpoint, e.g. 128000 rather than 131072.
    limit = min(ceiling, native) if type(native) is int and native > 0 else ceiling
    return [v for v in sorted({*TIERS, limit}) if spec.WINDOW < v <= limit]


def _preflight(client):
    raw = client.identity.get("preflight") or {}
    fields = ("level", "calibration_allowed", "peak", "budget", "margin", "reserve")
    return {name: raw.get(name) for name in fields}


def _exploration(data):
    # Weight-only load evidence and verified document capacity answer different questions.
    candidates = []
    for index, row in enumerate(data["models"]):
        tiers = row.get("contexts", []) if index else data["contexts"]
        passed = [r["context"] for r in tiers if r.get("status") == "verified"
                  and r.get("released") is True and _ready(r.get("memory", {}))]
        row["verified_context"] = max(passed, default=None)
        if row.get("status") == "verified" and passed:
            candidates.append({k: row.get(k) for k in
                               ("model", "backend", "digest", "weights", "quantization", "verified_context")})
        if tiers:
            row["context_stop"] = (tiers[-1]["status"] if tiers[-1]["status"] != "verified"
                                   else "ceiling" if tiers[-1]["context"] == data["ceiling"]
                                   else "native_limit" if tiers[-1]["context"] == row.get("max_context")
                                   else "not_requested")
    data["largest_verified_model"] = max(candidates, key=lambda x: x["weights"], default=None)
    data["widest_model"] = max(candidates, key=lambda x: x["verified_context"], default=None)
    data["exploration"] = {"tested": len(data["models"]), "verified": len(candidates),
                           "scope": "installed_only", "bound": "highest_observed",
                           "skipped": data.get("skipped", 0)}


def _summary(data):
    spec.evaluate(data)
    _exploration(data)
    confirmed = [row for row in data["contexts"] if row["status"] == "verified"
                 and row.get("released") and _ready(row.get("memory", {}))]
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
    if data["contexts"] and data["contexts"][-1]["status"] not in ("verified", "quick_excluded"):
        issues.append("context_" + data["contexts"][-1]["status"])
    if scores:
        weakest = min(scores, key=lambda s: s["value"])
        if weakest["value"] < 100:
            issues.append(weakest["axis"])
    data["bottlenecks"] = list(dict.fromkeys(issues))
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
    def session(self, artifact, context, prior=0, offload=None):
        self.checkpoint()
        if telemetry.snapshot().get("thermal_state") in ("serious", "critical"):
            raise RuntimeError("Thermal pressure")
        backend, model = artifact["backend"], artifact["model"]
        cls = endpoints.Client if backend == "gguf" else lab_local.Client
        self.active = cls(backend, model, context=context, concurrency=1, timeout=180)
        if offload:
            self.active.offload = offload
        self.active.verified_context = prior
        self.active.expected_digest = artifact["digest"]
        self.active.sampling = dict(temperature=0.0, top_p=1.0, top_k=0, think=False)
        try:
            self.checkpoint()
            with self.active as client:
                self.checkpoint()
                actual = spec.digest(client.identity.get("digest"))
                if (client.identity.get("managed") is not True or not actual
                        or (artifact["digest"] is not None and actual != artifact["digest"])
                        or client.identity.get("weights") != artifact["weights"]):
                    raise RuntimeError("Artifact changed")
                artifact["digest"] = actual
                yield client
                self.checkpoint()
        finally:
            self.active = None

    def _performance(self, client, data):
        prompts = [lab._prompt(spec.INPUT, spec.SEED+i, client.count) for i in range(data["protocol"]["repeats"])]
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
                self.progress("inference", completed=len(data["samples"]), total=data["protocol"]["repeats"])
        counts = [s["completion_tokens"] for s in data["samples"]]
        summary = meter.summary(sum(counts) if all(type(x) is int and x > 0 for x in counts) else None)
        summary.pop("samples", None)
        data["telemetry"] = summary

    def _questions(self, client, data, axis):
        method = data["protocol"]["agent_mode"] if axis == "agent" else "text"
        if method == "native" and client.identity["backend"] != "gguf":
            return
        chat = spec.portable(client.chat) if method == "portable" else client.chat
        self.progress(axis)
        for case in spec.cases(axis, data["mode"]):
            self.checkpoint()
            try:
                result = tasks.evaluate(case, chat, max_tokens=spec.OUTPUT, seed=spec.SEED)
            except (NotImplementedError, endpoints._HTTPError) as exc:
                if axis == "agent" and getattr(exc, "status", 400) in (400, 422, 501):
                    return
                raise
            data[axis].append(dict(id=case["id"], digest=case["digest"], status=result["status"],
                                   reason=result["reason"], method=method))

    def _long(self, client, context, row, retrieval):
        self.progress("long_context", context=context)
        for key in retrieval:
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

    def _tier(self, model, context, data, prior, *, contexts=None):
        self.progress("preflight", context=context)
        row = dict(context=context, cases=[], status="blocked", released=False)
        if contexts is None:
            contexts = data["contexts"]
        contexts.append(row)
        with self.session(model, context, prior) as client:
            row.update(status="incomplete", preflight=_preflight(client))
            if not prior:
                data["memory"] = client.identity["memory"]
                self._performance(client, data)
                self._questions(client, data, "quality")
            if data["mode"] != "quick":
                self._long(client, context, row, data["protocol"]["retrieval"])
            else:
                row["status"] = "quick_excluded"
            if not prior:
                if data["mode"] != "quick":
                    self._questions(client, data, "agent")
                data["identity"] = _identity(client.identity)
            row["memory"] = client.identity["memory"]
        row["released"] = True
        if not _ready(row["memory"]):
            row["status"] = "memory_unverified"
        if not prior:
            data["released"] = True
            data["status"] = "completed"

    def _scale(self, models, primary, data):
        for model in models:
            self.checkpoint()
            if model["model"] == primary["model"] and model["backend"] == primary["backend"]:
                continue
            row = dict(model=lab_models.label(model["backend"], model["model"]), backend=model["backend"],
                       digest=model["digest"], weights=model["weights"], status="blocked", context=spec.WINDOW)
            self.progress("model", model=row["model"])
            data["models"].append(row)
            with self.session(model, spec.WINDOW) as client:
                reply = _completion(client, "Count the integers from one to twenty.", 64)
                row["digest"] = model["digest"]
                row["memory"] = client.identity["memory"]
                row["quantization"] = _identity(client.identity)["quantization"]
                row["completion_tokens"] = reply.get("completion_tokens")
                valid = bool((reply.get("text") or "").strip()) and spec.positive(row["completion_tokens"])
                if valid and data.get("explore"):
                    first = dict(context=spec.WINDOW, cases=[], status="incomplete", released=False,
                                 memory=row["memory"], preflight=_preflight(client))
                    row["contexts"] = [first]
                    row["max_context"] = client.identity.get("max_context")
                    self._long(client, spec.WINDOW, first, data["protocol"]["retrieval"])
            valid = valid and _ready(row["memory"])
            row["status"] = "verified" if valid else "unverified"
            if not valid:
                return
            if not data.get("explore"):
                continue
            first["released"] = True
            for context in _ladder(data["ceiling"], row["max_context"]):
                previous = row["contexts"][-1]
                if previous["status"] != "verified":
                    break
                self._tier(model, context, data, previous["context"], contexts=row["contexts"])
                if not _ready(row["contexts"][-1]["memory"]):
                    data.update(probe_stopped=True, probe_reason="memory_unverified")
                    return

    def _devices(self, model, data):
        """Use the same pinned model twice. Requested offload isn't evidence of placement."""
        reference = None
        for target in ("cpu", "gpu"):
            self.progress("offload_" + target)
            row = {"device": target, "status": "unverified", "generation_tps": None, "samples": []}
            data["devices"].append(row)
            with self.session(model, spec.WINDOW, offload=target) as client:
                info = client.identity
                row["offloaded_layers"] = info.get("offloaded_layers")
                row["total_layers"] = info.get("total_layers")
                verified = (info.get("offload") == target and info.get("offload_verified") is True
                            and info.get("binary_digest") == data["identity"].get("binary_digest"))
                if verified:
                    _completion(client, "Count from one to ten.", 16)
                    for n in range(3):
                        self.checkpoint()
                        text, expected = lab._prompt(spec.INPUT, spec.SEED + n, client.count)
                        reply = _completion(client, text)
                        if (expected != spec.INPUT or reply.get("prompt_tokens") != expected
                                or reply.get("completion_tokens") != spec.OUTPUT
                                or reply.get("truncated") is not False or reply.get("context") != spec.WINDOW
                                or reply.get("generation_source") != "server" or reply.get("cache_hits")
                                or not spec.positive(reply.get("generation_tps"))
                                or not (reply.get("text") or "").strip()):
                            break
                        row["samples"].append({"digest": spec.fingerprint(text),
                                               "generation_tps": reply["generation_tps"]})
                row["memory"] = info["memory"]
            if not _ready(row["memory"]):
                row["status"] = "memory_unverified"
                data["probe_stopped"] = True
                return
            if len(row["samples"]) == 3:
                prompts = [s["digest"] for s in row["samples"]]
                if reference is None or reference == prompts:
                    row.update(status="verified", generation_tps=statistics.median(
                        s["generation_tps"] for s in row["samples"]))
                    reference = prompts
        cpu, gpu = data["devices"]
        if cpu["generation_tps"] and gpu["generation_tps"]:
            data["gpu_speedup"] = gpu["generation_tps"] / cpu["generation_tps"]

    def run(self, args):
        mode = args.mode
        if getattr(args, "explore", False):
            args.probe_models = args.probe_context = True
        if args.context is None:
            args.context = 131072 if getattr(args, "explore", False) else 32768
        if getattr(args, "ane", False):
            args.hardware = True
        if args.hardware_only and any((args.model, args.backend, args.reference, args.probe_models,
                                       args.probe_context, args.devices)):
            raise ValueError("--hardware-only cannot include model measurements")
        if mode == "quick" and any((args.probe_context, args.probe_models, args.devices)):
            raise ValueError("Select standard or pro for extended probes")
        host = capacity.device()
        data = dict(run=uuid.uuid4().hex, created=datetime.now(timezone.utc).isoformat(),
                    chip=host["chip"], os=host["os"], physical=host["physical"], version=__version__,
                    source="local", synthetic=False, protocol=spec.protocol(mode), identity={}, model=None,
                    mode=mode, hardware_only=args.hardware_only, devices=[], probe_stopped=False,
                    explore=getattr(args, "explore", False),
                    status="blocked", samples=[], contexts=[], models=[], quality=[], agent=[],
                    memory={}, telemetry={}, released=False, probe_context=args.probe_context,
                    probe_models=args.probe_models, ceiling=args.context)
        stage = "hardware"
        try:
            if args.hardware or args.hardware_only:
                self.progress("hardware", run=data["run"])
                data["hardware"] = hardware.run(host, mode, self.checkpoint, self.progress, ane=getattr(args, "ane", False))
                data["hardware_score"] = data["hardware"]["overall"]
                if args.hardware_only or data["hardware"]["status"] != "completed":
                    data["status"] = data["hardware"]["status"]
                    return _summary(data)
            self.progress("inventory", run=data["run"])
            primary, models, data["skipped"] = _inventory(args, self.stop)
            self.checkpoint()
            if not primary:
                data["status"] = "no_models"
                return _summary(data)
            method = args.agent_mode
            if method == "auto":
                method = "native" if primary["backend"] == "gguf" else "portable"
            data["agent_mode"] = method
            data["protocol"] = spec.protocol(mode, method)
            data["model"] = lab_models.label(primary["backend"], primary["model"])
            stage = "reference"
            self._tier(primary, spec.WINDOW, data, 0)
            data["reference"] = primary["digest"]
            if getattr(args, "standard_reference", False):
                if primary["digest"] != checkup_reference.DIGEST or primary["weights"] != checkup_reference.SIZE:
                    raise ValueError("Unexpected standard reference identity")
                data["standard_reference"] = dict(checkup_reference.REFERENCE)
            row = data["contexts"][0]
            viable = _ready(data["memory"]) and all(
                r["visible"] and spec.positive(r["completion_tokens"]) for r in data["samples"])
            data["models"].append(dict(model=data["model"], backend=primary["backend"], context=spec.WINDOW,
                                       weights=primary["weights"], digest=primary["digest"],
                                       max_context=data["identity"]["max_context"],
                                       quantization=data["identity"]["quantization"],
                                       status="verified" if viable else "unverified"))
            # A failed unrelated model must never suppress the selected model's context evidence.
            stage = "context"
            if viable and args.probe_context:
                for context in _ladder(args.context, data["identity"]["max_context"]):
                    if row["status"] != "verified":
                        break
                    self._tier(primary, context, data, row["context"])
                    row = data["contexts"][-1]
            if args.probe_context and (row["status"] != "verified" or row["context"] < args.context):
                data["probe_stopped"] = True
                data["probe_reason"] = "native_limit" if row["status"] == "verified" else row["status"]
            if not viable or not _ready(row.get("memory", {})):
                if args.probe_models or args.probe_context or args.devices:
                    data.update(probe_stopped=True, probe_reason="memory_unverified" if
                                not _ready(row.get("memory", {})) else "short_output")
                return _summary(data)
            if args.devices:
                stage = "devices"
                self._devices(primary, data)
                if data["devices"][-1]["status"] == "memory_unverified":
                    data["probe_reason"] = "memory_unverified"
                    return _summary(data)
            if args.probe_models:
                stage = "scale"
                self._scale(models, primary, data)
                if data["models"][-1]["status"] != "verified":
                    data.update(probe_stopped=True, probe_reason="model_unverified")
            self.checkpoint()
        except lab.ERRORS as exc:
            if isinstance(exc, ValueError) and not data["contexts"]:
                raise
            data["failure"] = type(exc).__name__
            if str(exc).startswith("本机容量预检未通过"):
                data["failure"] = "memory"
            elif str(exc) == "Thermal pressure":
                data["failure"] = "thermal"
            if self.stop.is_set():
                data["status"] = "stopped"
            elif data["status"] == "completed":
                data.update(probe_stopped=True, probe_reason=stage + "_failed")
            if stage == "scale" and data["models"]:
                tiers = data["models"][-1].get("contexts") or []
                if tiers and not tiers[-1].get("released") and tiers[-1].get("status") == "verified":
                    tiers[-1]["status"] = "release_unverified"
            if (stage in ("reference", "context") and data["contexts"]
                    and data["contexts"][-1]["status"] == "verified"):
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
        if args.standard_reference:
            if args.hardware or args.mode != "standard" or args.agent_mode == "native":
                raise ValueError("The fixed reference uses standard mode and portable tools")
            profile = spec.protocol("standard", "portable")
            profile["standard_reference"] = dict(checkup_reference.REFERENCE)
        else:
            profile = hardware.protocol(args.mode) if args.hardware else spec.protocol(args.mode, args.agent_mode or "native")
        print(encode(profile, args.json))
        return 0
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    with contextlib.closing(_db(home)) as db:
        if args.command == "checkup":
            def progress(phase, **kwargs):
                if args.events:
                    print(encode(dict(event="checkup", phase=phase, **kwargs), True), flush=True)

            checkup_reference.configure(args, home)
            reference = hardware.read_reference(args.compare) if args.compare else None
            if args.compare and args.out and args.compare.resolve() == args.out.resolve():
                raise ValueError("Choose separate output and reference paths")
            runner = Runner(progress)
            with exclusive(home), signals(runner):
                result = runner.run(args)
                if reference is not None:
                    try:
                        result["comparison"] = hardware.compare(result, reference)
                    except (ValueError, KeyError, TypeError, OverflowError, RecursionError, IndexError, AttributeError):
                        result["comparison"] = {"source": "external_unverified", "issues": ["invalid_reference"],
                                                "changes": []}
                record(db, result)
            if args.out:
                save(args.out, encode(result))
            if args.events:
                print(encode(dict(event="session_end", run=result["run"], status=result["status"]), True))
                return 0
        elif args.command == "checkup-history":
            fields = ("run", "created", "model", "chip", "status", "grade", "overall", "verified_context",
                      "mode", "model_score", "hardware_score")
            result = []
            for (payload,) in db.execute("SELECT data FROM reports ORDER BY rowid DESC"):
                row = json.loads(payload)
                result.append({k: row.get(k) for k in fields})
        else:
            row = db.execute("SELECT data FROM reports WHERE run=?", (args.run,)).fetchone()
            if not row:
                raise ValueError("Unknown checkup")
            result = json.loads(row[0])
    print(encode(result, args.json))
    return 0
