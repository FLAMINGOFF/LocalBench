"""Specialist task checks run offline and never invoke a model or code interpreter."""
import base64
import copy
import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from localbench import tasks


def answer(case, text, **kwargs):
    return tasks.evaluate(case, lambda *a, **kw: dict(text=text, **kwargs))


class SpecialistTests(unittest.TestCase):
    def test_serializable_replay(self):
        for suite, size in zip(tasks.SUITES, (8, 8, 8, 4, 4, 4, 3, 5)):
            with self.subTest(suite=suite):
                path = Path(__file__).resolve().parents[1] / "examples/sample.jsonl"
                cases = tasks.build(suite, dataset=path)
                self.assertEqual(cases, json.loads(json.dumps(tasks.build(suite, dataset=path))))
                self.assertEqual(len(set(c["id"] for c in cases)), size)
                self.assertEqual(len(set(c["digest"] for c in cases)), size)
                for case in cases:
                    result = tasks.demo(case)
                    self.assertTrue(result["passed"] and result["synthetic"])
                    self.assertTrue(all(call["synthetic"] for call in result["calls"]))
                    if suite not in ("tools", "agent", "long"):
                        self.assertFalse(answer(case, "intentionally wrong")["passed"])
        self.assertNotEqual(tasks.build("math", seed=0), tasks.build("math", seed=1))
        with self.assertRaises(ValueError):
            tasks.build("not-a-suite")

    def test_actual_scoring(self):
        question = tasks.build("math")[0]
        number = str(question["expected"])
        self.assertTrue(answer(question, number)["passed"])
        self.assertFalse(answer(question, "result = " + number)["passed"])
        self.assertFalse(answer(question, "NaN")["passed"])
        self.assertFalse(answer(question, number, finish_reason="length")["passed"])
        code = tasks.build("code")[-1]
        self.assertTrue(answer(code, json.dumps(code["expected"]))["passed"])
        self.assertFalse(answer(code, "def f(): pass")["passed"])
        self.assertFalse(answer(code, "[null, false, 0]")["passed"])

    def test_long_length_and_retrieval_are_independent(self):
        for ctx in (1024, 8192, 32768, 65536, 131072):
            cases = tasks.build("long", context=ctx, count=len)
            self.assertEqual([c["group"] for c in cases], ["retrieval"]*2 + ["reasoning"]*2)
            for case in cases:
                total = len(case["prompt"])
                self.assertGreaterEqual(total, (ctx-256)*.98)
                self.assertLessEqual(total, ctx-256)
                text = tasks.demo(case)["calls"][0]["text"]
                self.assertTrue(answer(case, text, prompt_tokens=total, truncated=False)["passed"])
                self.assertEqual(answer(case, "?", prompt_tokens=total, truncated=False)["status"], "fail")
                for changes in ({"prompt_tokens": total-1, "truncated": False}, {"prompt_tokens": total},
                                {"prompt_tokens": total, "truncated": True}):
                    result = answer(case, text, **changes)
                    self.assertTrue(result["details"]["answer_passed"])
                    self.assertEqual(result["status"], "unverified")
                    self.assertFalse(result["passed"])

    def test_long_no_tokenizer_and_bounds(self):
        def unsupported(text):
            raise NotImplementedError
        case = tasks.build("long", count=unsupported)[2]
        self.assertIsNone(case["input_tokens"])
        self.assertEqual(answer(case, case["expected"])["status"], "unverified")
        for context in (0, 512, 2**30):
            with self.assertRaises(ValueError):
                tasks.build("long", context=context)
        with self.assertRaises(ValueError):
            tasks.build("long", count=lambda _: 0)

    def test_vision_sends_actual_image_not_reference(self):
        case = tasks.build("vision")[0]
        def chat(messages, **options):
            self.assertEqual(len(messages), 1)
            text, image = messages[0]["content"]
            self.assertEqual(text, {"type": "text", "text": case["prompt"]})
            url = image["image_url"]["url"]
            self.assertTrue(url.startswith("data:image/png;base64,"))
            data = base64.b64decode(url.split(",")[1], validate=True)
            self.assertEqual(struct.unpack(">II", data[16:24]), (384, 384))
            size = struct.unpack(">I", data[33:37])[0]
            self.assertEqual(len(zlib.decompress(data[41:41+size])), 384 * (3*384 + 1))
            return dict(text=case["expected"])
        self.assertTrue(tasks.evaluate(case, chat)["passed"])

    def test_tools_strict_name_arity_and_argument_types(self):
        case = tasks.build("tools")[2]
        reply = tasks.demo(case)["calls"][0]
        good = reply["tool_calls"][0]
        self.assertTrue(answer(case, "", tool_calls=[good])["passed"])
        for bad in ([], [good, good], [dict(good, function={"name": "unapproved"})],
                    [dict(good, function={"name": "shipping", "arguments": '{"units":1,"units":2}'})],
                    [dict(good, function={"name": "shipping", "arguments": {"site": "here", "units": True}})]):
            self.assertFalse(answer(case, "", tool_calls=bad)["passed"])

    def test_agent_trace_cannot_skip_or_replace_a_step(self):
        case = tasks.build("agent")[2]
        trace = tasks.demo(case)["calls"]
        self.assertEqual(len(trace), 4)
        seen = []
        def chat(messages, *, seed, max_tokens, tools):
            self.assertEqual((seed, max_tokens), (9, 30))
            self.assertTrue(tools)
            self.assertEqual(len(messages), 2*len(seen) + 1)
            if seen:
                self.assertEqual(messages[-1]["role"], "tool")
                self.assertEqual(messages[-1]["tool_call_id"], messages[-2]["tool_calls"][0]["id"])
                self.assertEqual(json.loads(messages[-1]["content"]), case["steps"][len(seen)-1][2])
            seen.append(messages)
            return trace[len(seen)-1]
        result = tasks.evaluate(case, chat, seed=9, max_tokens=30)
        self.assertEqual(result["details"]["matched_tools"], 3)
        self.assertTrue(result["passed"])
        self.assertFalse(answer(case, str(case["expected"]))["passed"])
        for fault in ("reused_id", "wrong_argument", "extra_call", "wrong_final"):
            bad = copy.deepcopy(trace)
            if fault == "reused_id":
                bad[1]["tool_calls"][0]["id"] = bad[0]["tool_calls"][0]["id"]
            elif fault == "wrong_argument":
                bad[1]["tool_calls"][0]["function"]["arguments"] = '{"sku":"guess"}'
            elif fault == "extra_call":
                bad[-1] = bad[1]
            else:
                bad[-1]["text"] = "0"
            self.assertFalse(tasks.evaluate(case, lambda *a, **kw: bad.pop(0))["passed"])


class CustomDatasetTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "sample.jsonl"
        self.item = dict(prompt="Question", expected="answer", id="q")

    def build(self, *rows):
        self.path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf8")
        return tasks.build("custom", dataset=self.path)

    def test_all_rubrics(self):
        cases = self.build(self.item, dict(prompt="two", rubric="json", expected={"k": [1, False]}),
                           dict(prompt="three", rubric="number", expected=.3, tolerance=.01),
                           dict(prompt="four", rubric="contains", expected=["x", "y"]),
                           dict(prompt="five", rubric="any_of", answer=["yes", "YES"]))
        for case, ok, bad in zip(cases, ("answer", '{"k":[1,false]}', "0.31", "y x", "YES"),
                                 ("Answer", '{"k":[true,false]}', "0.311", "x", "yes!")):
            self.assertTrue(answer(case, ok)["passed"])
            self.assertFalse(answer(case, bad)["passed"])
        self.assertFalse(answer(cases[1], '{"k":0,"k":[1,false]}')["passed"])

    def test_unsafe_or_malformed_records_fail_without_echo(self):
        for invalid in [
            {}, {"rubric": "shell", "command": "private"}, {"extra": 1}, {"prompt": ""},
            {"image": "https://invalid.example/a.png"}, {"image": "../a.png"},
            {"image": "/etc/hosts"}, {"image": "data:image/png;base64,AA=="}, {"images": []},
            {"tolerance": 2}, {"expected": "x" * 65536}, {"expected": None},
            {"rubric": "number", "expected": False}, {"rubric": "contains", "expected": [""]},
        ]:
            with self.assertRaisesRegex(ValueError, "^invalid custom dataset at line 2$"):
                self.build(self.item, self.item | invalid | {"id": "q" if not invalid else "second"})
        self.path.write_text('{"prompt":"a","expected":"b","expected":"c"}')
        with self.assertRaises(ValueError):
            tasks.build("custom", dataset=self.path)
        with self.assertRaises(ValueError):
            self.build(*[dict(prompt="Q", expected="A") for _ in range(257)])
        self.path.write_bytes(b" " * (4 * 1024**2 + 1))
        with self.assertRaises(ValueError):
            tasks.build("custom", dataset=self.path)

    def test_image_inclusion_and_path_safety(self):
        image = self.path.with_name("tile.png")
        url = tasks.build("vision")[1]["images"][0]
        png = base64.b64decode(url.split(",")[1])
        image.write_bytes(png)
        self.assertEqual(self.build(self.item | {"image": "tile.png"})[0]["images"], [url])
        self.path.with_name("another.png").symlink_to(image)
        with self.assertRaises(ValueError):
            self.build(self.item | {"image": "another.png"})
        for payload in (b"not a PNG", png[:-1], png + b"trailing", png[:16] + b"\xff"*4 + png[20:]):
            image.write_bytes(payload)
            with self.assertRaises(ValueError):
                self.build(self.item | {"image": "tile.png"})
