"""Locale selection must preserve English markup and verbatim classic diagnostics."""

import copy
import re
import unittest
from html.parser import HTMLParser

from localbench import report, report_en
from tests.test_report import replay


class _Audit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.unsafe = []

    def handle_starttag(self, tag, attrs):
        if tag in {"img", "svg", "script", "iframe", "object", "link", "form"}:
            self.unsafe.append(tag)
        for k, v in attrs:
            if (
                k.startswith("on")
                or k == "src"
                or (k == "href" and not v.startswith("#"))
            ):
                self.unsafe.append(k)


class ClassicLanguagesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.view = report.build(
            replay(preset="studio", python=True, mode="quantization")
        )

    def test_navigation_and_raw_evidence_unchanged(self):
        english = report.html(self.view, language="en")
        self.assertEqual(english, report_en.render(self.view))
        self.assertIn("Classic benchmark · studio", english)
        self.assertIn("Chinese · first answers", english)
        self.assertIn("Synthetic demo · no hardware score", english)
        self.assertIn("Raw answers hidden", english)
        self.assertIn('lang="zh-CN"', report.html(self.view))
        for lang, labels in {
            "ja": [
                "概要",
                "同じ設問での時間比較",
                "検索と安定性",
                "速度とリソース",
                "設問別の根拠",
                "回答の原文は非表示",
                "シミュレーション",
            ],
            "ko": [
                "개요",
                "동일 문제 시간 비교",
                "검색 및 안정성",
                "속도 및 리소스",
                "문제별 근거",
                "답변 원문 숨김",
                "모의 실행",
            ],
        }.items():
            with self.subTest(lang=lang):
                page = report.html(self.view, lang)
                self.assertIn(f'<html lang="{lang}">', page)
                for label in labels:
                    self.assertIn(label, page)
                evidence = re.compile("<pre>.*?</pre>", re.DOTALL)
                self.assertEqual(evidence.findall(english), evidence.findall(page))
                visible = evidence.sub("", page)
                self.assertNotIn("First visible text", visible)
                self.assertNotIn("Classic benchmark", visible)
                self.assertEqual(
                    re.findall(r'href="#(.+?)"', page),
                    re.findall(r'<article id="(.+?)"', page),
                )
        self.assertEqual(english, report.html(self.view, "en"))

    def test_unknown_codes_and_model_names_are_not_interpreted_as_markup(self):
        view = copy.deepcopy(self.view)
        attack = (
            '</summary><img src="file:///bad" onerror="bad()"><script>bad()</script>'
        )
        view["run"] = attack
        view["configs"]["A"]["name"] = "Overview"
        view["configs"]["B"]["name"] = attack
        view["configs"]["A"]["zh"]["judged"] = attack
        view["attempts"][0].update(
            phase=attack,
            case=attack,
            raw="Overview · pass · " + attack,
            status=attack,
            round=attack,
        )
        for lang, notice in [
            ("en", "Includes retained answers"),
            ("ja", "保存した回答を含む"),
            ("ko", "보관한 답변 포함"),
        ]:
            with self.subTest(lang=lang):
                page = report.html(view, lang)
                self.assertIn("Overview · pass · &lt;/summary&gt;", page)
                self.assertIn("<b>A</b> Overview", page)
                self.assertIn(notice, page)
                self.assertNotIn(attack, page)
                parser = _Audit()
                parser.feed(page)
                self.assertEqual(parser.unsafe, [])
                self.assertIn("default-src 'none'", page)
        fallback = report_en.render(view, language=attack)
        self.assertIn('<html lang="en">', fallback)
