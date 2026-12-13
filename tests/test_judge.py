"""T11. All ordinary tests are offline and never execute a candidate."""

from contextlib import ExitStack
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from localbench import judge, suites


IMAGE = "sha256:" + "d" * 64
IDENTIFIER = "1" * 64
ENDPOINT = "unix:///var/run/docker.sock"


class JudgeTests(unittest.TestCase):
    def test_t11_remote_rejected_before_any_docker_request(self):
        for host in ("ssh://other", "tcp://127.0.0.1:2375", "tcp://remote"):
            with patch.dict(os.environ, DOCKER_HOST=host), patch.object(judge, "_cli") as cli:
                result = judge.grade("python-01", "", IMAGE, self.fail)
                self.assertEqual(result["status"], "incomplete")
                self.assertEqual(result["reason"], "remote_docker")
                cli.assert_not_called()
        with patch.object(judge, "_endpoint") as endpoint, self.assertRaises(judge.Unavailable):
            judge.check("python:latest")
        endpoint.assert_not_called()

    def test_t11_context_must_match_local_unix_socket(self):
        def context(host):
            return json.dumps([{"Endpoints": {"docker": {"Host": host}}}]).encode()
        with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_UNIX) as a, socket.socket(socket.AF_UNIX) as b:
            a.bind(tmp + "/a")
            b.bind(tmp + "/b")
            host = "unix://" + a.getsockname()
            with patch.dict(os.environ, DOCKER_HOST=host), patch.object(judge, "_cli") as cli:
                for other in ["tcp://remote", "unix://" + b.getsockname()]:
                    cli.return_value = context(other)
                    with self.assertRaises(judge.Unavailable):
                        judge._endpoint()
                cli.return_value = context(host)
                self.assertEqual(judge._endpoint(), "unix://" + os.path.realpath(a.getsockname()))
                self.assertNotIn("DOCKER_HOST", cli.call_args.args[1])

    def test_t11_missing_image_and_insufficient_limits_never_run(self):
        with patch.object(judge, "_endpoint", return_value=ENDPOINT), patch.object(judge, "_docker") as docker:
            docker.side_effect = judge.Unavailable("no_image")
            result = judge.grade("python-01", "not run", IMAGE, self.fail)
            self.assertEqual((result["status"], result["reason"]), ("incomplete", "image_unavailable"))
            self.assertEqual(docker.call_args.args, (ENDPOINT, "image", "inspect", IMAGE))
            docker.side_effect = [json.dumps([{"Id": IMAGE}]).encode(), b'{"OSType":"linux","MemoryLimit":false}']
            result = judge.grade("python-01", "", IMAGE, self.fail)
            self.assertEqual(result["reason"], "limits_unavailable")

    def test_t11_static_invocation(self):
        compile(judge._HARNESS, "<syntax only>", "exec")
        with patch.object(judge, "_docker", return_value=IDENTIFIER.encode()) as docker:
            self.assertEqual(judge._create(ENDPOINT, IMAGE, "name", "token"), IDENTIFIER)
            args = docker.call_args.args
        for flag, value in (("--network", "none"), ("--cap-drop", "ALL"), ("--pull", "never"),
                            ("--memory", "256m"), ("--memory-swap", "256m"), ("--cpus", "1"),
                            ("--pids-limit", "32"), ("--security-opt", "no-new-privileges=true"),
                            ("--log-driver", "none"), ("--user", "65534:65534")):
            self.assertEqual(args[args.index(flag) + 1], value)
        self.assertIn("--read-only", args)
        self.assertFalse({"--volume", "--mount", "--privileged"} & set(args))

    def test_t11_parent_compares_outputs_not_candidate_verdict(self):
        _, cases = suites.python_cases("python-10")
        results = [expected for args, expected in cases]
        self.assertEqual(judge._compare(json.dumps({"results": results}).encode(), cases)["status"], "pass")
        results[0] = 1  # Must be a boolean, even though Python considers True == 1.
        verdict = judge._compare(json.dumps({"results": results}).encode(), cases)
        self.assertEqual((verdict["status"], verdict["cases"]), ("fail", [1]))
        with self.assertRaises(judge.Unavailable):
            judge._compare(b'{"status":"pass"}', cases)
        with self.assertRaisesRegex(judge.Unavailable, "limits_unavailable"):
            judge._compare(b'{"infrastructure":"limits_unavailable"}', cases)

    def test_t11_refuse_if_daemon_drops_a_limit_before_start(self):
        resource = {"container_id": IDENTIFIER, "token": "key"}
        config = dict(NetworkMode="none", ReadonlyRootfs=True, CapDrop=["ALL"],
                      SecurityOpt=["no-new-privileges=true"], Tmpfs={"/tmp": "rw,size=16m"},
                      NanoCpus=10**9, PidsLimit=32, Memory=256 << 20, MemorySwap=256 << 20)
        obj = {"Id": IDENTIFIER, "Config": {"Labels": {judge._LABEL: "key"}, "User": "65534:65534"},
               "HostConfig": config, "State": {"Status": "created"}}
        with patch.object(judge, "_inspect", return_value=obj):
            judge._validate(ENDPOINT, resource)
            for change in [dict(PidsLimit=0), dict(MemorySwap=-1), dict(NanoCpus=0),
                           dict(Privileged=True), dict(Binds=["/host:/mounted"])]:
                obj["HostConfig"] = config | change
                with self.assertRaises(judge.Unavailable):
                    judge._validate(ENDPOINT, resource)

    def test_t11_failure_category_and_verified_release(self):
        for exc, released, expected in [
            (judge.Limit("execution_timeout"), True, "fail"),
            (judge.Limit("memory_limit"), True, "fail"),
            (judge.Unavailable("judge_failed"), True, "incomplete"),
            (judge.Limit("output_limit"), False, "incomplete"),
        ]:
            with ExitStack() as stack:
                for method, value in [("_prepare", (ENDPOINT, IMAGE)), ("_create", IDENTIFIER),
                                      ("_validate", None), ("recover", released)]:
                    stack.enter_context(patch.object(judge, method, return_value=value))
                start = stack.enter_context(patch.object(judge, "_start", side_effect=exc))
                registered = []
                outcome = judge.grade("python-01", "private-code", IMAGE, registered.append)
                self.assertEqual(outcome["status"], expected)
                self.assertEqual(outcome["released"], released)
                self.assertNotIn("private-code", repr([registered, outcome]))
                self.assertEqual(registered[-1]["container_id"], IDENTIFIER)
                self.assertNotIn("container_id", registered[0])
                name, params, inputs, code = json.loads(start.call_args.args[2])
                self.assertEqual((name, params, inputs[0], code), ("dedupe_keep_first", ["xs"], [[3, 1, 3, 2]], "private-code"))

    def test_t11_real_pipes_reject_combined_output_or_stall(self):
        # Trusted pipe fixtures, never a candidate.
        for script, reason in [
            ("import sys;print('A'*40000);print('B'*40000, file=sys.stderr)", "output_limit"),
            ("import time;time.sleep(5)", "execution_timeout"),
        ]:
            with subprocess.Popen([sys.executable, "-I", "-c", script], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
                try:
                    with patch.object(judge, "_TIME_LIMIT", .5), self.assertRaisesRegex(judge.Limit, reason):
                        judge._exchange(proc, b"payload")
                finally:
                    proc.kill()

    def test_t11_wrong_container_identity_never_removed(self):
        token = "a" * 64
        resource = dict(kind="docker", endpoint=judge._endpoint_digest(ENDPOINT), token=token,
                        name="localbench-" + token, container_id=IDENTIFIER)
        with patch.object(judge, "_endpoint", return_value=ENDPOINT), patch.object(judge, "_docker") as docker:
            docker.return_value = b"b" * 64
            self.assertFalse(judge.recover(resource))
            self.assertEqual(docker.call_count, 1)

    def test_t11_recover_owned_container_and_check_absence(self):
        token = "a" * 64
        resource = dict(kind="docker", endpoint=judge._endpoint_digest(ENDPOINT),
                        name="localbench-" + token, token=token)
        obj = {"Id": IDENTIFIER, "Name": "/" + resource["name"], "Config": {"Labels": {judge._LABEL: token}}}
        with patch.object(judge, "_endpoint", return_value=ENDPOINT), patch.object(judge, "_docker") as docker:
            docker.side_effect = [IDENTIFIER.encode(), json.dumps([obj]).encode(), b"", b""]
            self.assertTrue(judge.recover(resource))
            self.assertEqual(docker.call_args_list[2].args,
                             (ENDPOINT, "container", "rm", "--force", IDENTIFIER))
            self.assertEqual(docker.call_count, 4)

    @unittest.skipUnless(os.environ.get("LOCALBENCH_TEST_IMAGE"), "requires a pinned local Docker image with cgroups")
    def test_t11_local_container_integration(self):
        image = os.environ["LOCALBENCH_TEST_IMAGE"]
        judge.check(image)
        for body, expected in [
            ("return list(dict.fromkeys(xs))", "ok"),
            ("return []", "wrong_answer"),
            ("import os", "not_pure"),
            ("return [0] * 100000000", "memory_limit"),
            ("return [0] * 100000", "output_limit"),
            ("while True: pass", "execution_timeout"),
        ]:
            registered = []
            verdict = judge.grade("python-01", "def dedupe_keep_first(xs):\n    " + body, image, registered.append)
            self.assertEqual(verdict["reason"], expected)
            self.assertTrue(verdict["released"])
            self.assertTrue(all(judge.recover(r) for r in registered))

    @unittest.skipUnless(os.environ.get("LOCALBENCH_TEST_IMAGE"), "requires a pinned local Docker image with cgroups")
    def test_t11_imported_assertions_container_integration(self):
        image = os.environ["LOCALBENCH_TEST_IMAGE"]
        judge.check(image)
        fixtures = [
            ("HumanEval", "bounds",
             "def check(candidate):\n"
             "    assert candidate([3, -2, 5]) == (-2, 5)\n"
             "    assert candidate([7]) == (7, 7)",
             "def bounds(xs):\n    return (min(xs), max(xs))"),
            ("MBPP", "describe",
             "assert describe((1.5, 2.5)) == {'size': 2, 'first': 1.5}\n"
             "assert describe(()) == {'size': 0, 'first': None}",
             "def describe(xs):\n    return {'size': len(xs), 'first': xs[0] if xs else None}"),
        ]
        for suite, name, checks, correct in fixtures:
            for source, status in [(correct, "pass"), (f"def {name}(xs):\n    return None", "fail")]:
                with self.subTest(suite=suite, expected=status):
                    registered = []
                    verdict = judge.grade_assertions(name, checks, suite == "HumanEval",
                                                     source, image, registered.append)
                    self.assertEqual(verdict["status"], status, verdict)
                    self.assertEqual(verdict["tests"], 2)
                    self.assertEqual(verdict["cases"], [] if status == "pass" else [1, 2])
                    self.assertTrue(verdict["released"])
                    self.assertTrue(registered[-1]["container_id"])
                    self.assertTrue(all(judge.recover(r) for r in registered))
