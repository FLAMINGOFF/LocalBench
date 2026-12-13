"""Original local fixtures exercise v0.5 grading without any external services."""

import base64
import io
import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from localbench import judge, tasks
from localbench.task_lab import apply_patch


def score(case, text, **kwargs):
    return tasks.evaluate(case, lambda *_a, **_kw: dict(text=text), **kwargs)


class QualityTests(unittest.TestCase):
    def test_authored_parallel_items_and_filters(self):
        cn = tasks.build("bilingual", limit=0, language="zh")
        en = tasks.build("bilingual", limit=0, language="en")
        self.assertEqual(len(cn), 54)
        self.assertEqual([(v["pair"], v["expected"]) for v in cn], [(v["pair"], v["expected"]) for v in en])
        for difficulty in ("easy", "medium", "hard"):
            rows = tasks.build("bilingual", limit=0, language="zh", difficulty=difficulty)
            self.assertEqual(len(rows), 18)
            self.assertEqual(
                tasks.case_count("bilingual", limit=0, task_language="zh", difficulty=difficulty), len(rows)
            )
            self.assertTrue(all(tasks.demo(row)["details"]["language"] == "zh" for row in rows))

    def test_probes_never_show_previous_answer(self):
        for name in ("contamination", "consistency"):
            q = tasks.build(name)[0]
            histories = []

            def chat(messages, **_kw):
                histories.append(messages)
                return dict(text=str(q["expected"]))

            r = tasks.evaluate(q, chat)
            self.assertEqual(len(r["calls"]), 2)
            self.assertTrue(all(len(m) == 1 for m in histories))
            self.assertNotEqual(histories[0], histories[1])
            if name == "contamination":
                self.assertTrue(r["details"]["contamination_signal"])
                self.assertFalse(r["passed"])
            else:
                self.assertTrue(r["details"]["consistent"])
                self.assertTrue(r["passed"])

    def test_engineering_requires_every_file_and_correct_context(self):
        q = tasks.build("engineering", difficulty="hard", limit=1)[0]
        self.assertTrue(score(q, q["expected"])["passed"])
        self.assertFalse(score(q, q["expected"].split("--- a/api.txt")[0])["passed"])
        with self.assertRaises(ValueError):
            apply_patch(q["files"], q["expected"].replace("a/schema.py", "a/../schema.py"))
        with self.assertRaises(ValueError):
            apply_patch(q["files"], q["expected"].replace("-def ", "-unexpected "))

    def test_rag_citations_and_measurements(self):
        case = tasks.build("rag", difficulty="hard", limit=1)[0]
        result = score(case, json.dumps(case["expected"] | {"sources": []}))
        self.assertFalse(result["passed"])
        self.assertTrue(result["details"]["answer_passed"])
        self.assertFalse(result["details"]["citations_passed"])
        self.assertEqual(result["details"]["recall_at_k"], 1.0)

    def test_real_media_payloads(self):
        for suite in ("audio", "video", "chart"):
            case = tasks.build(suite, limit=1)[0]

            def chat(messages, **kw):
                _, *items = messages[0]["content"]
                if suite == "audio":
                    raw = base64.b64decode(items[0]["input_audio"]["data"])
                    with wave.open(io.BytesIO(raw), "rb") as f:
                        self.assertEqual(f.getframerate(), 16000)
                        self.assertGreater(f.getnframes(), 5000)
                else:
                    self.assertEqual(
                        len({item["image_url"]["url"] for item in items}), 4 if suite == "video" else 1
                    )
                return dict(text=str(case["expected"]))

            self.assertTrue(tasks.evaluate(case, chat)["passed"])

    def test_judge_is_separate_from_objective_score(self):
        q = tasks.build("math")[0]

        def local(messages, **kwargs):
            self.assertEqual(messages[0]["role"], "system")
            self.assertEqual(json.loads(messages[1]["content"])["candidate"], "wrong")
            return {"text": '{"score":1}'}

        verdict = score(q, "wrong", judge_chat=local)
        self.assertFalse(verdict["passed"])
        self.assertTrue(verdict["details"]["judge_passed"])
        self.assertEqual(len(verdict["calls"]), 1)
        invalid = lambda *_a, **_k: dict(text='{"score":1,"score":0}')
        self.assertEqual(score(q, "wrong", judge_chat=invalid)["details"]["judge_status"], "unverified")


class ExternalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "records.jsonl"

    def case(self, name, row):
        self.path.write_text(json.dumps(row), encoding="utf8")
        return next(iter(tasks.Dataset(self.path, name)))

    def test_objective_labels(self):
        data = [
            (
                "gpqa-diamond",
                {
                    "Question": "Q",
                    "Correct Answer": "blue",
                    "Incorrect Answer 1": "red",
                    "Incorrect Answer 2": "pink",
                    "Incorrect Answer 3": "yellow",
                },
                None,
            ),
            ("bbh", dict(input="Q", target="yes"), "Yes"),
            ("arc", dict(question="Q", choices=dict(label=["1", "2"], text=["x", "y"]), answerKey="1"), "A"),
            ("hellaswag", dict(ctx="Q", endings=["bad", "good"], label="1"), "B"),
            ("aime", dict(problem="Q", answer="007"), r"\boxed{7}"),
            ("olympiadbench", dict(question="Q", final_answer=["1/4"]), "0.25"),
            (
                "longbench-v2",
                dict(
                    context="book",
                    question="Q",
                    choice_A="1",
                    choice_B="2",
                    choice_C="3",
                    choice_D="4",
                    answer="D",
                ),
                "D",
            ),
            ("infinitebench", dict(context="dialog", input="Q", answer=["Right"]), "right"),
            ("truthfulqa", dict(question="Q", mc1_targets=dict(choices=["x", "y"], labels=[0, 1])), "B"),
            ("halueval", dict(question="Q", answer="fiction", hallucination="yes"), "YES"),
        ]
        for fmt, row, text in data:
            with self.subTest(fmt=fmt):
                q = self.case(fmt, row)
                if fmt == "gpqa-diamond":
                    text = next(line[0] for line in q["prompt"].splitlines() if line.endswith("blue"))
                self.assertTrue(score(q, text)["passed"])
                self.assertFalse(score(q, "incorrect")["passed"])

    def test_ifeval_unsupported_is_unknown(self):
        row = dict(
            prompt="Say ok",
            instruction_id_list=["keywords:existence", "punctuation:no_comma"],
            kwargs=[{"keywords": ["ok"]}, {}],
        )
        case = self.case("ifeval", row)
        self.assertTrue(score(case, "OK")["passed"])
        self.assertEqual(score(case, "ok,no")["details"]["instruction_accuracy"], 0.5)
        row["instruction_id_list"][0] = "unrecognized"
        self.assertEqual(score(self.case("ifeval", row), "ok")["status"], "unverified")

    def test_imo_requires_judge(self):
        case = self.case("imo", dict(problem="prove Q", solution="proof"))
        self.assertEqual(score(case, "claim")["status"], "unverified")
        self.assertTrue(
            score(case, "candidate", judge_chat=lambda *a, **kw: dict(text='{"score":1}'))["passed"]
        )

    def test_visual_and_anls(self):
        image = tasks.build("vision")[0]["images"][0]
        q = self.case("mmmu", dict(question="Q", options="['one','two']", image_1=image, answer="A"))
        self.assertTrue(score(q, "A")["passed"])
        q = self.case(
            "mathvista", dict(question="Q", answer_type="float", answer="2.5", precision=1, image=image)
        )
        self.assertTrue(score(q, "2.51")["passed"])
        q = self.case("docvqa", dict(question="Q", answers=["March"], image=image))
        self.assertAlmostEqual(score(q, "Marsh")["details"]["anls"], 0.8)

    def test_embedding_ranking(self):
        class Client:
            def chat(self, *a, **kw):
                raise AssertionError("chat should never receive retrieval tasks")

            def embeddings(self, texts):
                return {
                    "vectors": [[1, 0] if t in ("q", "answer") else [0, 1] for t in texts],
                    "total_s": 0.1,
                }

        for name in ("beir", "mteb"):
            case = self.case(name, dict(query="q", documents={"a": "wrong", "b": "answer"}, qrels={"b": 1}))
            result = tasks.evaluate(case, Client().chat)
            self.assertEqual(result["details"]["ndcg"], 1.0)
            self.assertEqual(result["details"]["mrr"], 1.0)
            self.assertNotIn("vectors", str(result))

    def test_external_code_no_execution_without_container(self):
        plus = self.case(
            "evalplus",
            dict(
                prompt="def f(x):",
                entry_point="f",
                base_input=[[2]],
                plus_input=[[3]],
                base_output=[3],
                plus_output=[4],
            ),
        )
        live = self.case(
            "livecodebench",
            dict(
                question_content="Task",
                metadata="{}",
                public_test_cases=[{"input": "ok", "output": "ok"}],
                private_test_cases="encoded",
            ),
        )
        for case in (plus, live):
            self.assertEqual(score(case, "pass")["reason"], "code_judge_required")
            with patch.object(judge, "_grade") as runner:
                result = tasks.judge_code(case, "sample", None, None)
                self.assertFalse(result["passed"])
                runner.assert_not_called()
        fixture = tasks.build("engineering")[0]
        swe = self.case(
            "swe-bench-verified",
            dict(problem_statement="Bug", files=fixture["files"], patch=fixture["expected"]),
        )
        self.assertTrue(score(swe, fixture["expected"])["passed"])
        self.assertEqual(score(swe, "unrelated")["status"], "unverified")
