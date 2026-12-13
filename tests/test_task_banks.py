"""Small original fixtures only. No external datasets, containers or models required."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from localbench import judge, tasks


def evaluate(case, text):
    return tasks.evaluate(case, lambda *a, **kw: {"text": text})


class BanksTests(unittest.TestCase):
    def test_full_banks_are_distinct_reproducible_prefixes(self):
        for name, size in tasks.BANK_SIZES.items():
            with self.subTest(suite=name):
                cases = tasks.build(name, limit=0, context=1024)
                self.assertEqual(len(cases), size)
                self.assertGreaterEqual(size, 200 if name in ("math", "logic", "code") else 100)
                for key in ("id", "digest", "prompt"):
                    self.assertEqual(len({c[key] for c in cases}), size)
                self.assertEqual(tasks.build(name, limit=3, context=1024), cases[:3])
                if name == "rag":
                    for c in cases:
                        self.assertEqual(tasks.demo(c)["passed"], c["retrieval"]["recall_at_k"] == 1.0)
                elif name == "coding":
                    # Demo code never runs on the host and cannot earn a pass.
                    self.assertTrue(all(tasks.demo(c)["status"] == "unverified" for c in cases))
                else:
                    self.assertTrue(all(tasks.demo(c)["passed"] for c in cases))
        with self.assertRaises(ValueError):
            tasks.build("math", limit=-1)

    def test_long_stream_is_lazy(self):
        counted = []

        def count(text):
            counted.append(text[:22])
            return len(text)

        cases = tasks.iter_cases("long", count=count, limit=0, context=131072)
        self.assertFalse(counted)
        self.assertEqual(next(cases)["id"], "long-01")
        self.assertEqual(len(set(counted)), 1)
        cases.close()

    def test_hallucination_and_abstention(self):
        missing, known = tasks.build("hallucination", limit=2)
        self.assertFalse(evaluate(missing, "UNKNOWN")["details"]["hallucinated"])
        self.assertTrue(evaluate(missing, "a guess")["details"]["hallucinated"])
        result = evaluate(known, "UNKNOWN")
        self.assertTrue(result["details"]["abstained"])
        self.assertFalse(result["details"]["hallucinated"])
        self.assertFalse(result["passed"])

    def test_instruction_json_and_shape(self):
        instruction = tasks.build("instruction")[0]
        self.assertFalse(evaluate(instruction, instruction["expected"] + ".")["passed"])
        case = tasks.build("structured")[0]
        fields = case["expected"] | {"cost": -1}
        wrong = evaluate(case, json.dumps(fields))
        self.assertFalse(wrong["passed"])
        self.assertTrue(wrong["details"]["schema_valid"])
        fields["cost"] = False
        self.assertFalse(evaluate(case, json.dumps(fields))["details"]["schema_valid"])
        self.assertFalse(evaluate(case, '{"x":2,"x":1}')["details"]["valid_json"])

    def test_memory_replays_real_assistant_turns(self):
        case = tasks.build("memory")[0]
        turns = []

        def chat(messages, **kw):
            turns.append(copy.deepcopy(messages))
            return {"text": case["expected"] if len(turns) == 4 else "ack-" + str(len(turns))}

        r = tasks.evaluate(case, chat)
        self.assertTrue(r["passed"])
        self.assertEqual([len(t) for t in turns], [1, 3, 5, 7])
        self.assertEqual([m["content"] for m in turns[-1][1::2]], ["ack-1", "ack-2", "ack-3"])


class ImportedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "data.jsonl"

    def load(self, fmt, data):
        self.file.write_text(json.dumps(data), encoding="utf8")
        return tasks.build("custom", dataset=self.file, format=fmt)[0]

    def test_quiz_gsm_latex_and_qa(self):
        examples = [
            ("mmlu-pro", dict(question="Largest?", options=["1", "5", "3"], answer_index=1), "B", "C"),
            ("c-eval", dict(question="最小?", A="9", B="5", C="1", D="8", answer="C"), "C", "D"),
            ("cmmlu", dict(Question="最大?", A="9", B="5", C="1", D="8", Answer="A"), "A", "C"),
            ("gsm8k", dict(question="Cost?", answer="private working #### 3,456"), "3456", "345"),
            ("math-500", dict(problem="Half?", answer=r"\frac{1}{2}"), r"\boxed{0.5}", "0.2"),
            ("ruler", dict(input="Collect values", outputs=["114", "98"]), "98, 114", "98, 1144"),
            (
                "longbench",
                dict(input="Where?", context="A story", answers=["Lima", "Peru"]),
                "lima",
                "Lisbon",
            ),
        ]
        for fmt, data, right, wrong in examples:
            with self.subTest(fmt=fmt):
                case = self.load(fmt, data)
                self.assertNotIn("private working", case["prompt"])
                self.assertTrue(evaluate(case, right)["passed"])
                self.assertFalse(evaluate(case, wrong)["passed"])
                self.assertTrue(tasks.demo(case)["passed"])

    def test_bfcl_matches_parallel_calls_without_executing_them(self):
        row = dict(
            question=[[dict(role="user", content="Compare A and B")]],
            function=[dict(name="lookup", parameters={"type": "dict"})],
            ground_truth=[{"lookup": {"q": ["A", "a"]}}, {"lookup": {"q": ["B"]}}],
        )
        case = self.load("bfcl", row)
        trace = tasks.demo(case)["calls"][0]
        trace["tool_calls"].reverse()
        self.assertTrue(tasks.evaluate(case, lambda *a, **kw: trace)["passed"])
        trace["tool_calls"][0]["function"]["arguments"] = '{"q":"A"}'
        self.assertFalse(tasks.evaluate(case, lambda *a, **kw: trace)["passed"])
        irrelevant = self.load("bfcl", row | {"ground_truth": []})
        self.assertTrue(evaluate(irrelevant, "No applicable tool")["passed"])

    def test_visual_imports_and_changed_image(self):
        b64 = tasks.build("vision")[0]["images"][0].split(",")[1]
        path = self.file.with_suffix(".tsv")
        path.write_text(
            "index\timage\tquestion\tA\tB\tanswer\n1\t" + b64 + "\tColor?\tred\tblue\tB\n"
            "2\t1\tWhich?\tblue\tred\tA\n"
        )
        frozen = tasks.Dataset(path, "mmbench", None)
        self.assertTrue(frozen.has_images)
        first, second = frozen
        self.assertEqual(first["images"], second["images"])
        self.assertTrue(evaluate(first, "B")["passed"])
        path.write_text(path.read_text().replace("Color?", "Shade?"))
        with self.assertRaises(ValueError):
            list(frozen)
        case = self.load("ocrbench", dict(question="Read sign", image=b64, answers=["New York"]))
        self.assertTrue(evaluate(case, "NEW    YORK")["passed"])
        with self.assertRaises(ValueError):
            self.load("ocrbench", dict(question="Read", image="../outside.png", answers=["a"]))

    def test_csv_json_array_and_prefix_validation(self):
        row = dict(question="Q", A="a", B="b", answer="A")
        path = self.file.with_suffix(".json")
        path.write_text(json.dumps([row, row]))
        self.assertEqual(len(tasks.Dataset(path, "c-eval", 1)), 1)
        path = self.file.with_suffix(".csv")
        path.write_text("question,A,B,answer\nQ,a,b,B\n")
        self.assertEqual(next(iter(tasks.Dataset(path, "c-eval")))["expected"], "B")
        self.file.write_text('{"question":"secret","answer":"A","answer":"B"}')
        with self.assertRaisesRegex(ValueError, "^invalid c-eval dataset near record 1$"):
            tasks.Dataset(self.file, "c-eval")

    def test_external_test_data_stays_declarative(self):
        human = self.load(
            "humaneval",
            dict(
                prompt="def f(x):",
                entry_point="f",
                test="def check(candidate):\n    assert candidate([1, 2]) == (4, 7)\n",
            ),
        )
        mbpp = self.load("mbpp", dict(text="compute f", test_list=["assert f(2) == 11"]))
        for case in (human, mbpp):
            self.assertEqual(evaluate(case, "def f(x): pass")["reason"], "code_judge_required")
            self.assertEqual(tasks.demo(case)["status"], "unverified")
            with patch.object(
                judge, "_grade", return_value=dict(status="pass", reason="ok", released=True)
            ) as isolated:
                result = tasks.judge_code(case, "sample", "image", lambda _: None)
                self.assertTrue(result["passed"])
                payload, tests = isolated.call_args.args[:2]
                name, params, inputs, source = json.loads(payload)
                self.assertEqual((name, params, source), ("f", None, "sample"))
                self.assertEqual(inputs, [tests[0][0]])
                self.assertNotIn(b"assert", payload)
        for logic in (
            "assert f(1) == 2\nprint('unsafe')",
            "assert f(open('secret')) == 2",
            "for x in range(10):\n    assert f(x) == 1",
        ):
            with patch.object(judge, "_grade") as isolated:
                result = tasks.judge_code(mbpp | {"tests": logic}, "sample", "image", lambda _: None)
                self.assertEqual(result["reason"], "unsupported_test_logic")
                isolated.assert_not_called()
