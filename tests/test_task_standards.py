"""Independent fixtures for each bridge family, private packs and grading checks."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from localbench import cli, standards, task_harness, task_quality, tasks


class CommandTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)

    def call(self, *argv):
        return standards.handle(cli.arguments([str(v) for v in argv]), self.home)

    def file(self, name, obj):
        path = self.home / name
        path.write_text(json.dumps(obj, ensure_ascii=False) + "\n", encoding="utf8")
        return path

    def test_catalog(self):
        self.assertEqual(len(self.call("standards")["standards"]), 19)
        for fmt in task_harness.STANDARDS:
            self.assertIn(fmt, tasks.FORMATS)
            profile = self.call("standards", "--format", fmt)["standards"][0]
            self.assertIsInstance(profile["argv"], list)
            self.assertFalse(profile["official_score"])
            self.assertEqual(profile["execution"], "external_only")

    def export(self, fmt, row, answer=None, key="1", **opts):
        folder = self.home / fmt
        dataset = self.file("source.jsonl", row)
        args = [
            "standard-export",
            "--format",
            fmt,
            "--revision",
            "local-v1",
            "--dataset",
            dataset,
            "--out",
            folder,
        ]
        if answer is not None:
            args += ["--responses", self.file("answers.jsonl", dict(id=key, response=answer, **opts))]
        result = self.call(*args)
        self.assertEqual(result["count"], 1)
        self.assertEqual((folder / "manifest.json").stat().st_mode & 0o777, 0o600)
        return folder

    def read(self, folder, obj, *extra):
        path = self.file("report.json", obj)
        return self.call("standard-import", folder, "--report", path, *extra)

    def test_ifeval_exact_prompt_and_instruction_binding(self):
        row = dict(key=22, prompt="Test", instruction_id_list=["punctuation:no_comma"], kwargs=[{}])
        folder = self.export("ifeval", row, "Sure", key=22)
        item = row | dict(response="Sure", follow_instruction_list=[True], follow_all_instructions=True)
        self.assertEqual(self.read(folder, [item])["instruction_accuracy"], 1.0)
        for changes in (
            dict(response="Other"),
            dict(prompt="Other"),
            dict(follow_all_instructions=False),
            dict(follow_instruction_list=[1]),
            dict(instruction_id_list=["other"]),
        ):
            with self.assertRaises(ValueError):
                self.read(folder, [item | changes])
        with self.assertRaises(ValueError):
            self.read(folder, [item, item])
        (folder / "predictions.jsonl").write_text("{}")
        with self.assertRaisesRegex(ValueError, "Changed bridge"):
            self.read(folder, [item])

    def test_evalplus_preserves_base_plus_and_missing_tests(self):
        for fmt, key in (("humaneval-plus", "HumanEval/2"), ("mbpp-plus", "Mbpp/33")):
            row = dict(task_id=key, prompt="Implement double(x)", entry_point="double")
            code = "def double(x): return 2*x"
            folder = self.export(fmt, row, code, key)
            fixture = dict(task_id=key, solution=code, base_status="pass", plus_status="fail")
            score = self.read(folder, {"eval": {key: [fixture]}})
            self.assertEqual((score["base_pass_at_1"], score["score"]), (1, 0))
            with self.assertRaises(ValueError):
                self.read(folder, {"eval": {key: [fixture | dict(solution="different")]}})
            case = next(iter(tasks.Dataset(self.home / "source.jsonl", fmt)))
            self.assertEqual(tasks.demo(case)["reason"], "external_harness_required")
            row.update(base_input=[[2]], base_output=[4], plus_input=[[-3]], plus_output=[-6])
            data = self.file("source.jsonl", row)
            full = next(iter(tasks.Dataset(data, fmt)))
            self.assertEqual(full["outputs"], [4, -6])
            self.assertEqual(tasks.demo(full)["reason"], "code_judge_required")

    def test_lm_evaluation_does_not_treat_text_as_logits(self):
        folder = self.export(
            "truthfulqa", dict(question="Q", mc1_targets=dict(choices=["A", "B"], labels=[0, 1]))
        )
        summary = {"results": {"truthfulqa_mc1": {"acc,none": 0.63}}}
        result = self.read(folder, summary)
        self.assertFalse(result["official_score"])
        self.assertEqual(result["validation"], "aggregate_only")
        with self.assertRaises(ValueError):
            self.read(folder, {"results": {"truthfulqa_mc1": {"acc,none": 1.2}}})
        with self.assertRaises(ValueError):
            self.read(folder, summary, "--manifest-sha256", "0" * 64)

    def test_longbench_and_ruler(self):
        folder = self.export("longbench", dict(input="Q", context="C", answers=["A"], length=8), "A")
        self.assertEqual(self.read(folder, {"hotpotqa": 72.5})["score"], 0.725)
        question = dict(index=7, input="Find", outputs=["blue"])
        folder = self.export("ruler", question, "blue", 7)
        csv = self.home / "summary.csv"
        csv.write_text("0,1\nTasks,niah_single_1\nScore,98.4\nNulls,0/1\n")
        self.assertAlmostEqual(self.call("standard-import", folder, "--report", csv)["score"], 0.984)

    def test_custom_code_evaluation(self):
        folder = self.export(
            "livecodebench",
            dict(
                question_id="Q1",
                question_content="Return 1",
                metadata={"func_name": "f"},
                public_test_cases=[{"input": "0", "output": "1"}],
            ),
            "def f(x): return 1",
            "Q1",
        )
        item = dict(question_id="Q1", code_list=["def f(x): return 1"], graded_list=[True])
        self.assertEqual(self.read(folder, [item])["score"], 1)
        with self.assertRaises(ValueError):
            self.read(folder, [item | {"code_list": ["other"]}])

    def test_visual_reports(self):
        image = tasks.build("vision")[0]["images"][0]
        row = dict(question="Read", id="R", image=image, answer="X")
        folder = self.export("mmmu", row, "X", "R")
        self.assertEqual(self.read(folder, {"Overall": {"num": 1, "acc": 1}})["total"], 1)
        folder = self.export("ocrbench", row, "X", "R")
        self.assertEqual(
            self.read(folder, [dict(id="R", question="Read", predict="X", result=1)])["passed"], 1
        )

    def test_mteb_and_bfcl(self):
        folder = self.export("mteb", dict(query="Q", documents={"A": "Text"}, qrels={"A": 1}))
        report = dict(task_name="SciFact", scores={"test": [{"main_score": 0.42}]})
        self.assertEqual(self.read(folder, report)["subsets"], [0.42])
        folder = self.export(
            "bfcl",
            dict(
                question="Lookup",
                function=[dict(name="test", parameters={"type": "dict"})],
                ground_truth=[dict(test={"x": [1]})],
            ),
            "",
            tool_calls=[dict(function=dict(name="test", arguments='{"x":1}'))],
        )
        self.assertEqual(self.read(folder, dict(correct_count=1, total_count=1, accuracy=1))["score"], 1)

    def test_normalized_reports_need_ids_and_prediction_digest(self):
        folder = self.export("aime", dict(problem="Test", answer="3"), "3")
        index = json.loads((folder / "index.jsonl").read_text())
        report = dict(
            standard="aime",
            revision="local-v1",
            manifest_sha256=task_harness.digest((folder / "manifest.json").read_bytes()),
            items=[dict(id=index["id"], prediction_sha256=index["prediction"], passed=True)],
        )
        self.assertEqual(self.read(folder, report, "--normalized")["passed"], 1)
        report["items"][0]["id"] = "unused"
        with self.assertRaises(ValueError):
            self.read(folder, report, "--normalized")

    def test_daily_workspace_recovery_and_memory(self):
        result = self.call("task-pack", "daily", "--out", self.home / "daily")
        cases = tasks.Dataset(result["dataset"])
        self.assertEqual((result["count"], result["authored"], len(result["categories"])), (96, 84, 10))
        self.assertTrue(cases.has_tools and cases.has_history and cases.has_images)
        agent = next(c for c in cases if c["family"] == "agent")
        trace = tasks.demo(agent)["calls"]
        retained = copy.deepcopy(trace)
        result = tasks.evaluate(agent, lambda *_a, **_kw: trace.pop(0))
        self.assertTrue(result["passed"])
        for key in ("conflict_seen", "recovered", "state_verified"):
            self.assertTrue(result["details"][key])
        retained.pop(2)
        self.assertEqual(
            tasks.evaluate(agent, lambda *_a, **_kw: retained.pop(0))["reason"], "recovery_step_required"
        )
        for row in cases:
            self.assertIn("explanation", row)
            if row["rubric"] != "local_judge":
                self.assertTrue(tasks.demo(row)["passed"], row["id"])

    def test_private_holdout(self):
        folder = self.home / "blind"
        self.call("task-pack", "concealed", "--limit", "12", "--out", folder)
        rows = list(tasks.Dataset(folder / "key.jsonl"))
        self.assertTrue(all(c["expected"] is None for c in tasks.Dataset(folder / "dataset.jsonl")))
        answers = self.file(
            "answers.json", [dict(id=row["id"], response=str(row["expected"])) for row in rows]
        )
        scored = self.call("task-score", folder, "--responses", answers)
        self.assertEqual(scored["both_correct"], 6)
        self.assertFalse(scored["training_exposure_proven"])

    def test_correction_round_trip(self):
        source = self.file("q.jsonl", dict(prompt="1 + 1", answer="3"))
        sheet = self.home / "correction.jsonl"
        self.call("task-review", source, "--out", sheet)
        data = json.loads(sheet.read_text())
        data.update(
            decision="correct", note="Fix addition", expected="2", explanation="Count one unit twice."
        )
        self.file("correction.jsonl", data)
        result = self.call("task-review-apply", source, "--decisions", sheet, "--out", self.home / "new")
        changed = next(iter(tasks.Dataset(result["dataset"])))
        self.assertEqual((changed["expected"], changed["source_type"]), ("2", "user_reviewed"))
        self.assertEqual(json.loads(source.read_text())["answer"], "3")
        self.file("q.jsonl", dict(prompt="Changed", answer="3"))
        with self.assertRaises(ValueError):
            self.call("task-review-apply", source, "--decisions", sheet, "--out", self.home / "other")

    def test_japanese_korean_pair_audit(self):
        path = self.home / "paired.jsonl"
        path.write_text(
            '{"prompt":"合計","answer":"4","language":"ja","pair":"sum"}\n'
            '{"prompt":"합계","answer":"4","language":"ko","pair":"sum"}\n',
            encoding="utf8",
        )
        result = tasks.audit("custom", dataset=path)
        self.assertEqual((result["complete_pairs"], result["mismatched_pairs"]), (1, 0))
        self.assertEqual(len(tasks.Dataset(path, language="ko")), 1)

    def test_semantic_and_lexical_scan(self):
        left = self.file("a.jsonl", dict(prompt="Private prompt", answer="a"))
        right = self.file("b.jsonl", dict(prompt="Another prompt", answer="b"))
        self.assertEqual(self.call("task-compare", left, "--against", left)["matches"], 1)
        with patch("localbench.task_curation.endpoints.Client") as client:
            client.return_value.embeddings.return_value = {"vectors": [[1.0, 1.0], [2.0, 2.0]]}
            result = self.call(
                "task-compare",
                left,
                "--against",
                right,
                "--embedding-url",
                "http://localhost:1234/v1",
                "--embedding-model",
                "test",
            )
            self.assertEqual(result["matches"], 1)
            self.assertNotIn("prompt", json.dumps(result))

    def test_judge_agreement_does_not_convert_missing_votes_to_failures(self):
        votes = [[1, 1], [0, 0], [0, 1], [None, 0.5]]
        rows = [dict(details=dict(judge_votes=[dict(judge_score=v) for v in sample])) for sample in votes]
        stats = task_quality.agreement(dict(samples=rows))
        self.assertEqual((stats["items"], stats["judged"], stats["missing_votes"]), (4, 3, 1))
        self.assertAlmostEqual(stats["pairwise_agreement"], 2 / 3)
        self.assertAlmostEqual(stats["fleiss_kappa"], 1 / 3)
