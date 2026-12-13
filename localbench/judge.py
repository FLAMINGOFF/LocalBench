"""Optional Python scoring. Never parse or execute a candidate on the host.

The selected local Docker daemon and the image itself must be trusted. Python
syntax restrictions enforce the task contract, not container isolation.
"""

from __future__ import annotations

import ast
import hashlib
import json
import math
import os
import re
import secrets
import selectors
import subprocess
import tempfile
import time
from pathlib import Path

from .suites import equal_result, python_cases

_OUTPUT_LIMIT = 64 * 1024
_TIME_LIMIT = 5
_ID = r"[a-f0-9]{64}"
_LABEL = "org.localbench.judge"
# Sent as a constant program, separate from untrusted stdin. No expected answers
# and no scoring logic are sent to the candidate environment.
_HARNESS = r'''
from __future__ import annotations
import ast, builtins, json, re, sys

def limits_applied():
    # Verify effective cgroups inside the private namespace. An accepted Docker
    # flag alone is insufficient when the daemon cannot enforce a controller.
    def read(field):
        with open("/sys/fs/cgroup/" + field) as f:
            return f.read().strip()
    try:
        try:
            memory = int(read("memory.max"))
        except FileNotFoundError:
            memory = int(read("memory/memory.limit_in_bytes"))
            swap = int(read("memory/memory.memsw.limit_in_bytes")) - memory
            pids = int(read("pids/pids.max"))
            quota = int(read("cpu/cpu.cfs_quota_us"))
            period = int(read("cpu/cpu.cfs_period_us"))
        else:
            swap = int(read("memory.swap.max"))
            pids = int(read("pids.max"))
            quota, period = map(int, read("cpu.max").split())
        return memory == 256 << 20 and swap == 0 and pids == 32 and quota == period > 0
    except (OSError, ValueError):
        return False

def evaluate():
    if not limits_applied():
        return {"infrastructure": "limits_unavailable"}
    name, params, cases, source = json.load(sys.stdin)
    imported = params is None
    source = source.strip()
    if source.startswith("```"):
        block = re.fullmatch(r"```(?:python)?[ \t]*\r?\n(.*?)\r?\n```", source, re.S | re.I)
        if not block:
            return {"error": "format"}
        source = block[1]
    if "```" in source:
        return {"error": "format"}
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {"error": "syntax"}
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        return {"error": "format"}
    fn = tree.body[0]
    args = fn.args
    if (fn.name != name or fn.decorator_list or args.defaults or args.posonlyargs or
        args.vararg or args.kwarg or args.kwonlyargs or
        (not imported and [x.arg for x in args.args] != params)):
        return {"error": "signature"}
    for node in ast.walk(tree):
        if node is not fn and isinstance(node, (
            ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal, ast.ClassDef,
            ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.Yield, ast.YieldFrom
        )):
            return {"error": "not_pure"}
        if ((isinstance(node, ast.Name) and node.id.startswith("__")) or
            (isinstance(node, ast.Attribute) and node.attr.startswith("_"))):
            return {"error": "not_pure"}
    names = ("abs all any bin bool chr dict divmod enumerate filter float hex int isinstance len list map max min "
             "ord range reversed round set slice sorted str sum tuple zip Exception ValueError IndexError")
    allowed = {k: getattr(builtins, k) for k in names.split()}
    ns = {"__builtins__": allowed}
    exec(compile(tree, "<candidate>", "exec"), ns)

    def valid(value):
        if imported and type(value) is tuple:
            return all(valid(v) for v in value)
        if type(value) is list:
            return all(valid(v) for v in value)
        if type(value) is dict:
            return all(type(k) is str and valid(v) for k,v in value.items())
        return type(value) in (bool, int, str) or imported and type(value) in (float, type(None))

    def unpack(value):
        if not isinstance(value, list):
            return value
        tag, body = value
        if tag == "dict":
            return {k:unpack(v) for k,v in body.items()}
        return (list if tag == "list" else tuple)(unpack(v) for v in body)

    def pack(value):
        if type(value) is dict:
            return ["dict", {k:pack(v) for k,v in value.items()}]
        if type(value) in (tuple, list):
            return [type(value).__name__, [pack(v) for v in value]]
        return value

    results = []
    for i, inputs in enumerate(cases, 1):
        if imported:
            inputs = [unpack(v) for v in inputs]
        before = json.dumps(inputs)
        value = ns[name](*inputs)
        if not valid(value) or before != json.dumps(inputs):
            return {"error": "type_or_mutation", "case": i}
        results.append(pack(value) if imported else value)
    return {"results": results}

try:
    print(json.dumps(evaluate(), allow_nan=False))
except MemoryError:
    print('{"error":"memory_limit"}')
except BaseException:
    print('{"error":"candidate_error"}')
'''


class Unavailable(RuntimeError):
    """Infrastructure failure. Does not count against a model."""


class Limit(RuntimeError):
    """Candidate reached the isolation budget."""


def _json(data: bytes):
    try:
        return json.loads(data)
    except (ValueError, RecursionError) as exc:
        raise Unavailable("invalid_docker_response") from exc


def _cli(args: list[str], env: dict) -> bytes:
    try:
        return subprocess.run(["docker", *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, env=env, timeout=10, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        raise Unavailable("docker_unavailable") from None


def _socket(host: str) -> Path:
    if not isinstance(host, str) or not host.startswith("unix:///"):
        raise Unavailable("remote_docker")
    try:
        path = Path(host.removeprefix("unix://")).resolve(strict=True)
        if path.is_socket():
            return path
    except (ValueError, OSError, RuntimeError):
        pass
    raise Unavailable("docker_socket_unavailable")


def _endpoint() -> str:
    # Inspect the active context *without* the host override. The CLI otherwise
    # constructs a synthetic default context that simply echoes DOCKER_HOST.
    override = os.environ.get("DOCKER_HOST")
    requested = _socket(override) if override else None
    env = {k: os.environ[k] for k in ("PATH", "HOME", "DOCKER_CONFIG", "DOCKER_CONTEXT") if k in os.environ}
    data = _json(_cli(["context", "inspect"], env))
    try:
        host = data[0]["Endpoints"]["docker"]["Host"]
    except (IndexError, KeyError, TypeError):
        raise Unavailable("unknown_docker_context") from None
    current = _socket(host)
    if requested and requested != current:
        raise Unavailable("docker_context_mismatch")
    return "unix://" + str(current)


def _docker(endpoint: str, *args: str) -> bytes:
    # An empty CLI configuration avoids injecting configured proxy credentials.
    with tempfile.TemporaryDirectory(prefix="localbench-docker-") as config:
        return _cli(["--config", config, "--host", endpoint, *args], {"PATH": os.environ.get("PATH", os.defpath)})


def _inspect(endpoint: str, kind: str, identifier: str) -> dict:
    data = _json(_docker(endpoint, kind, "inspect", identifier))
    if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], dict):
        raise Unavailable("invalid_docker_response")
    return data[0]


def _prepare(image: str) -> tuple[str, str]:
    if not image or not re.fullmatch(rf"(?:[a-z0-9][a-z0-9./_:-]*@)?sha256:{_ID}", image):
        raise Unavailable("image_digest_required")
    endpoint = _endpoint()
    try:
        meta = _inspect(endpoint, "image", image)
    except Unavailable:
        raise Unavailable("image_unavailable") from None
    image_id = meta.get("Id", "")
    if (not re.fullmatch(rf"sha256:{_ID}", image_id)
            or ("@" not in image and image_id != image)
            or ("@" in image and not any(ref.endswith("@" + image.split("@")[1])
                                         for ref in meta.get("RepoDigests") or []))):
        raise Unavailable("image_digest_mismatch")
    if (meta.get("Config") or {}).get("Volumes"):
        raise Unavailable("image_declares_volumes")
    info = _json(_docker(endpoint, "info", "--format", "{{json .}}"))
    if (not isinstance(info, dict) or info.get("OSType") != "linux"
            or not all(info.get(key) is True for key in
                       ("MemoryLimit", "SwapLimit", "CpuCfsQuota", "PidsLimit"))):
        raise Unavailable("limits_unavailable")
    return endpoint, image_id


def check(image: str) -> None:
    _prepare(image)


def _create(endpoint: str, image_id: str, name: str, token: str) -> str:
    result = _docker(
        endpoint, "container", "create", "--interactive", "--name", name,
        "--label", f"{_LABEL}={token}", "--pull", "never", "--network", "none",
        "--user", "65534:65534", "--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=16m",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges=true", "--no-healthcheck",
        "--cgroupns", "private", "--cpus", "1", "--memory", "256m", "--memory-swap", "256m", "--pids-limit", "32",
        "--ulimit", "core=0:0", "--log-driver", "none", "--workdir", "/tmp",
        "--entrypoint", "python3", image_id, "-I", "-B", "-S", "-c", _HARNESS,
    )
    identifier = result.strip().decode("ascii", errors="replace")
    if not re.fullmatch(_ID, identifier):
        raise Unavailable("invalid_container_id")
    return identifier


def _validate(endpoint: str, resource: dict):
    obj = _inspect(endpoint, "container", resource["container_id"])
    hc, cfg = obj["HostConfig"], obj["Config"]
    if (obj.get("Id") != resource["container_id"] or cfg["Labels"].get(_LABEL) != resource["token"]
            or obj["State"]["Status"] != "created" or cfg["User"] != "65534:65534"
            or hc.get("NetworkMode") != "none" or hc.get("Privileged") or not hc.get("ReadonlyRootfs")
            or hc.get("Binds") or hc.get("CapAdd") or "ALL" not in (hc.get("CapDrop") or [])
            or not any(x in ("no-new-privileges", "no-new-privileges=true") for x in (hc.get("SecurityOpt") or []))
            or any(m["Type"] != "tmpfs" for m in obj.get("Mounts", []))
            or "size=16m" not in (hc.get("Tmpfs") or {}).get("/tmp", "")
            or hc.get("NanoCpus") != 10**9 or hc.get("PidsLimit") != 32
            or hc.get("Memory") != 256 << 20 or hc.get("MemorySwap") != 256 << 20):
        raise Unavailable("unverified_isolation")


def _exchange(proc: subprocess.Popen, payload: bytes) -> tuple[int, bytes]:
    """Bound both output pipes and input delivery, including a stalled Docker CLI."""
    deadline = time.monotonic() + _TIME_LIMIT
    output = bytearray()
    total = 0
    with selectors.DefaultSelector() as sel:
        sel.register(proc.stdin, selectors.EVENT_WRITE)
        sel.register(proc.stdout, selectors.EVENT_READ)
        sel.register(proc.stderr, selectors.EVENT_READ)
        while sel.get_map():
            left = deadline - time.monotonic()
            if left <= 0:
                raise Limit("execution_timeout")
            for key, _ in sel.select(left):
                if key.fileobj is proc.stdin:
                    try:
                        payload = payload[os.write(key.fd, payload[:4096]):]
                    except BrokenPipeError:
                        payload = b""
                    if not payload:
                        sel.unregister(proc.stdin)
                        proc.stdin.close()
                else:
                    chunk = os.read(key.fd, 16_384)
                    if not chunk:
                        sel.unregister(key.fileobj)
                    total += len(chunk)
                    if total > _OUTPUT_LIMIT:
                        raise Limit("output_limit")
                    if key.fileobj is proc.stdout:
                        output.extend(chunk)
    try:
        return proc.wait(timeout=max(0, deadline - time.monotonic())), bytes(output)
    except subprocess.TimeoutExpired:
        raise Limit("execution_timeout") from None


def _start(endpoint: str, identifier: str, payload: bytes) -> bytes:
    with tempfile.TemporaryDirectory(prefix="localbench-docker-") as cfg, subprocess.Popen(
        ["docker", "--config", cfg, "--host", endpoint, "container", "start",
         "--interactive", "--attach", identifier],
        env={"PATH": os.environ.get("PATH", os.defpath)}, stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ) as proc:
        try:
            rc, output = _exchange(proc, payload)
        finally:
            if proc.poll() is None:
                proc.kill()
    state = _inspect(endpoint, "container", identifier)["State"]
    if state.get("OOMKilled"):
        raise Limit("memory_limit")
    if rc or state.get("Status") != "exited" or state.get("ExitCode") != 0:
        raise Unavailable("judge_failed")
    return output


def _endpoint_digest(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode()).hexdigest()


def recover(resource: dict) -> bool:
    """Never remove an unverifiable container, even after interruption."""
    try:
        token = resource["token"]
        if (resource["kind"] != "docker" or not re.fullmatch(_ID, token)
                or resource["name"] != "localbench-" + token):
            return False
        endpoint = _endpoint()
        if _endpoint_digest(endpoint) != resource["endpoint"]:
            return False
        query = ["container", "ls", "--all", "--no-trunc", "--quiet", "--filter", f"label={_LABEL}={token}"]
        ids = _docker(endpoint, *query).split()
        if not ids:
            return True
        identifier = ids[0].decode("ascii")
        if (len(ids) != 1 or not re.fullmatch(_ID, identifier)
                or resource.get("container_id") not in (None, identifier)):
            return False
        obj = _inspect(endpoint, "container", identifier)
        if (obj.get("Id") != identifier or obj.get("Name") != "/" + resource["name"]
                or obj["Config"]["Labels"].get(_LABEL) != token):
            return False
        _docker(endpoint, "container", "rm", "--force", identifier)
        return not _docker(endpoint, *query).strip()
    except (Unavailable, OSError, KeyError, TypeError, ValueError, AttributeError):
        return False


def _compare(output: bytes, cases: list) -> dict:
    obj = _json(output)
    if isinstance(obj, dict) and obj.get("infrastructure") == "limits_unavailable":
        raise Unavailable("limits_unavailable")
    errors = ("format", "syntax", "signature", "not_pure", "memory_limit", "candidate_error", "type_or_mutation")
    if isinstance(obj, dict) and obj.get("error") in errors:
        index = obj.get("case")
        failed = [index] if type(index) is int and 1 <= index <= len(cases) else []
        return {"status": "fail", "reason": obj["error"], "cases": failed}
    results = obj.get("results") if isinstance(obj, dict) else None
    if not isinstance(results, list) or len(results) != len(cases):
        raise Unavailable("judge_protocol_error")
    failed = [i for i, (value, (_, expected)) in enumerate(zip(results, cases), 1)
              if not equal_result(value, expected)]
    return {"status": "fail" if failed else "pass", "reason": "wrong_answer" if failed else "ok",
            "cases": failed}


def grade(case_id: str, source: str, image: str, register) -> dict:
    signature, cases = python_cases(case_id)
    name, params = signature[:-1].split("(")
    payload = json.dumps([name, params.split(", "), [args for args, _ in cases], source]).encode()
    return _grade(payload, cases, image, register)


def _grade(payload, cases, image, register, *, capture=False, strip_output=False):
    resource = None
    released = True
    try:
        endpoint, image_id = _prepare(image)
        token = secrets.token_hex(32)
        resource = {"kind": "docker", "name": "localbench-" + token, "token": token,
                    "endpoint": _endpoint_digest(endpoint)}
        register(dict(resource))  # A crash during create still leaves a recoverable record.
        identifier = _create(endpoint, image_id, resource["name"], token)
        resource["container_id"] = identifier
        register(dict(resource))
        _validate(endpoint, resource)
        output = _start(endpoint, identifier, payload)
        if capture or strip_output:
            obj = _json(output)
            values = obj.get("results") if isinstance(obj,dict) else None
            if capture:
                if not isinstance(values,list) or len(values)!=len(cases):
                    raise Unavailable("unsupported_reference")
                result=dict(status="reference",reason="reference_checked",values=values)
            else:
                if isinstance(values,list):
                    obj["results"]=[v.strip() if isinstance(v,str) else v for v in values]
                result=_compare(json.dumps(obj).encode(),cases)
        else:
            result=_compare(output,cases)
    except Limit as exc:
        result = {"status": "fail", "reason": str(exc)}
    except Unavailable as exc:
        result = {"status": "incomplete", "reason": str(exc)}
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, AttributeError):
        result = {"status": "incomplete", "reason": "judge_unavailable"}
    finally:
        if resource is not None:
            released = recover(resource)
    if not released:
        result = {"status": "incomplete", "reason": "release_unconfirmed"}
    return {**result, "released": released}


def _literal(node, depth=0):
    """Translate a tiny data grammar. Never evaluate dataset statements or expressions."""
    if depth > 16:
        raise ValueError
    if isinstance(node, ast.Constant):
        value = node.value
        if type(value) in (bool, int, str, type(None)) or (type(value) is float and math.isfinite(value)):
            return value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _literal(node.operand, depth+1)
        if type(value) in (int,float):
            return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, (ast.List, ast.Tuple)):
        return ["list" if isinstance(node,ast.List) else "tuple", [_literal(v, depth+1) for v in node.elts]]
    if isinstance(node, ast.Dict):
        values = {}
        for k,v in zip(node.keys, node.values):
            key = _literal(k, depth+1)
            if type(key) is not str or key in values:
                raise ValueError
            values[key] = _literal(v, depth+1)
        return ["dict",values]
    raise ValueError


def _assertions(checks, name, human):
    if not isinstance(checks, str) or not 1 <= len(checks) <= 65536 or not name.isidentifier():
        raise ValueError
    tree = ast.parse(checks)
    nodes = tree.body
    if human:
        # Standard HumanEval records may include a literal METADATA dictionary.
        if nodes and isinstance(nodes[0], ast.Assign) and len(nodes[0].targets) == 1:
            target = nodes[0].targets[0]
            if not isinstance(target, ast.Name) or target.id != "METADATA":
                raise ValueError
            _literal(nodes[0].value)
            nodes = nodes[1:]
        if (len(nodes) != 1 or not isinstance(nodes[0], ast.FunctionDef) or nodes[0].name != "check"
                or len(nodes[0].args.args) != 1 or nodes[0].decorator_list):
            raise ValueError
        name = nodes[0].args.args[0].arg
        nodes = nodes[0].body
    if not 1 <= len(nodes) <= 256:
        raise ValueError
    cases = []
    for node in nodes:
        if not isinstance(node, ast.Assert):
            raise ValueError
        test = node.test
        expected = True
        if isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq):
            expected = _literal(test.comparators[0])
            test = test.left
        elif isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
            expected, test = False, test.operand
        if (not isinstance(test, ast.Call) or not isinstance(test.func, ast.Name)
                or test.func.id != name or test.keywords):
            raise ValueError
        cases.append(([_literal(v) for v in test.args], expected))
    return cases


def grade_assertions(name, checks, human, source, image, register):
    """Only literal inputs enter a container. The assertion answers remain here."""
    try:
        cases = _assertions(checks, name, human)
    except (ValueError, TypeError, SyntaxError, RecursionError, OverflowError):
        return dict(status="incomplete", reason="unsupported_test_logic", released=True)
    if not image or register is None:
        return dict(status="incomplete",reason="judge_unavailable",released=True)
    payload = json.dumps([name, None, [args for args, _ in cases], source]).encode()
    result = _grade(payload, cases, image, register)
    result["tests"] = len(cases)
    return result

def _data(value, depth=0):
    if depth>16:
        raise ValueError
    if type(value) in (bool,int,str,type(None)) or type(value) is float and math.isfinite(value):
        return value
    if type(value) is list:
        return ["list",[_data(v,depth+1) for v in value]]
    if type(value) is dict:
        return ["dict",{k:_data(v,depth+1) for k,v in value.items()}]
    raise ValueError


def grade_examples(case,source,image,register):
    """Run reference and submission in separate containers, never in this process."""
    if not image or register is None:
        return dict(status="incomplete",reason="judge_unavailable",released=True)
    try:
        inputs=[[_data(v) for v in params] for params in case["inputs"]]
        labels=[_data(v) for v in case["outputs"]]
    except (ValueError,TypeError,RecursionError):
        return dict(status="incomplete",reason="unsupported_test_logic",released=True)
    def payload(code):
        return json.dumps([case["entry"],None,inputs,code]).encode()
    if case.get("reference"):
        ref=_grade(payload(case["reference"]),inputs,image,register,capture=True)
        if not ref["released"] or ref["status"]!="reference":
            return dict(status="incomplete",reason="reference_unavailable",released=ref["released"])
        labels=ref["values"]
    if len(inputs)!=len(labels) or not labels:
        return dict(status="incomplete",reason="missing_reference",released=True)
    tests=list(zip(inputs,labels,strict=True))
    outcome=_grade(payload(source),tests,image,register,strip_output=case["mode"]=="stdin")
    outcome["tests"]=len(tests)
    return outcome
