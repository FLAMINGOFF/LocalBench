"""Classic HTML labels for English, Japanese and Korean. Evidence stays verbatim."""

from collections import defaultdict

from .report import _STYLE, _ctx, _details, _gib, _json, _number, _ratio, _table, _text

# Keys are also the exact English labels. Only fixed labels and protocol codes
# pass through this table. Never substitute text in completed HTML or JSON.
_LABELS = {
    "Measure": ("測定項目", "측정 항목"),
    "First visible text after launch": (
        "起動から最初の応答まで",
        "시작부터 첫 응답까지",
    ),
    "Short prompts · first text": ("短い質問 · 最初の応答", "짧은 질문 · 첫 응답"),
    "Short prompts · end to end": ("短い質問 · 合計時間", "짧은 질문 · 총 시간"),
    "Chinese · first answers": ("中国語 · 初回回答", "중국어 · 첫 답변"),
    "Python · first answers": ("Python · 初回回答", "Python · 첫 답변"),
    "Peak system memory increase": (
        "システムの最大メモリ増加量",
        "시스템 최대 메모리 증가량",
    ),
    "Consecutive retrieval tiers from 8K": (
        "8K から連続合格した検索範囲",
        "8K부터 연속 통과한 검색 구간",
    ),
    "Goal assessment": ("目標の達成状況", "목표 달성 여부"),
    "{judged} judged · {missing} missing · {timeouts} timed out": (
        "採点済み {judged} · 欠測 {missing} · タイムアウト {timeouts}",
        "채점 {judged}개 · 누락 {missing}개 · 시간 초과 {timeouts}개",
    ),
    "First text excludes blank or thinking-only output. Short prompt timings use medians. "
    "A dash means evidence was unavailable. The host memory delta includes background activity.": (
        (
            "最初の応答には空白や推論過程のみの出力を含めません。短い質問の時間は中央値です。"
            "ダッシュは測定データがないことを示します。メモリの増加量にはバックグラウンド処理も含まれます。"
        ),
        (
            "첫 응답에서 공백이나 추론 과정만 있는 출력은 제외합니다. 짧은 질문의 시간은 중앙값입니다. "
            "대시는 측정 근거가 없음을 의미합니다. 시스템 메모리 증가량에는 백그라운드 작업도 포함됩니다."
        ),
    ),
    "First text": ("最初の応答", "첫 응답"),
    "Total time": ("合計時間", "총 시간"),
    "Inconclusive": ("判定不能", "판정 불가"),
    "Seconds": ("秒", "초"),
    "Pairs": ("ペア数", "쌍 수"),
    "Median B − A": ("B − A の中央値", "B − A 중앙값"),
    "Faster": ("速い方", "더 빠른 모델"),
    "Supported comparison": ("比較可能な範囲", "비교 가능 범위"),
    "Strict attribution is unavailable. These timings describe the tested configurations.": (
        "差の原因は特定できません。表示時間は今回の構成での測定結果です。",
        "차이의 원인을 특정할 수 없습니다. 표시된 시간은 이번 구성에서 측정한 결과입니다.",
    ),
    "Matched cases and attribution evidence": (
        "対応する設問と比較の根拠",
        "대응하는 문제와 비교 근거",
    ),
    "Paired timings": ("同じ設問での時間比較", "동일 문제 시간 비교"),
    "Original recommendations and goal evidence": (
        "推奨事項の原文と目標判定の根拠",
        "권장 사항 원문 및 목표 판정 근거",
    ),
    "Overview": ("概要", "개요"),
    "Length verified": ("長さを確認済み", "길이 확인"),
    "Retrieved": ("検索成功", "검색 성공"),
    "Evidence": ("根拠", "근거"),
    "Window": ("コンテキスト長", "컨텍스트 길이"),
    "Sustained": ("連続実行", "지속 실행"),
    "Status": ("状態", "상태"),
    "In window": ("時間内に完了", "시간 내 완료"),
    "Correct": ("正解", "정답"),
    "Late": ("時間外", "시간 초과"),
    "Detail": ("詳細", "세부 정보"),
    "Retrieval and stability": ("検索と安定性", "검색 및 안정성"),
    "Cache · token/s": ("キャッシュ · トークン/秒", "캐시 · 토큰/초"),
    "Uncached input": ("未キャッシュ入力", "캐시되지 않은 입력"),
    "MLX prompt": ("MLX プロンプト", "MLX 프롬프트"),
    "Native decode": ("ネイティブデコード", "네이티브 디코딩"),
    "Client": ("クライアント", "클라이언트"),
    "System": ("システム", "시스템"),
    "Samples": ("サンプル", "샘플"),
    "Peak increase": ("最大増加量", "최대 증가량"),
    "Initial swap": ("開始時スワップ", "시작 시 스왑"),
    "Swap increase": ("スワップ増加量", "스왑 증가량"),
    "Final swap": ("終了時スワップ", "종료 시 스왑"),
    "Gaps": ("欠測区間", "측정 공백"),
    "Plan and preflight": ("計画と事前チェック", "계획 및 사전 점검"),
    "Run diagnostics": ("実行時の診断情報", "실행 진단 정보"),
    "Speed and resources": ("速度とリソース", "속도 및 리소스"),
    "Model": ("モデル", "모델"),
    "Case": ("設問", "문제"),
    "Round": ("ラウンド", "회차"),
    "attempts": ("回の試行", "회 시도"),
    "Events": ("イベント", "이벤트"),
    "Case evidence": ("設問別の根拠", "문제별 근거"),
    "Synthetic demo · no hardware score": (
        "シミュレーション · 実機の成績はありません",
        "모의 실행 · 실제 기기 점수 없음",
    ),
    "Includes retained answers": ("保存した回答を含む", "보관한 답변 포함"),
    "Raw answers hidden": ("回答の原文は非表示", "답변 원문 숨김"),
    "Classic benchmark": ("クラシックベンチマーク", "클래식 벤치마크"),
    "Seed": ("シード", "시드"),
    "Offline report": ("オフラインレポート", "오프라인 보고서"),
    "pass": ("合格", "통과"),
    "fail": ("不合格", "실패"),
    "complete": ("完了", "완료"),
    "completed": ("完了", "완료"),
    "done": ("正常終了", "정상 종료"),
    "failed": ("実行失敗", "실행 실패"),
    "incomplete": ("未完了", "미완료"),
    "partial": ("一部完了", "일부 완료"),
    "na": ("対象外", "해당 없음"),
    "pending": ("判定待ち", "판정 대기"),
    "unverified": ("未検証", "미검증"),
    "untested": ("未測定", "미측정"),
    "interrupted": ("中断", "중단"),
    "running": ("実行中", "실행 중"),
    "paused": ("一時停止", "일시 정지"),
    "stopped": ("停止", "중지"),
    "skipped": ("スキップ", "건너뜀"),
    "unset": ("目標未設定", "목표 미설정"),
    "quick": ("クイックチェック", "빠른 점검"),
    "standard": ("標準比較", "표준 비교"),
    "studio": ("大規模モデル検証", "대형 모델 검증"),
    "quantization": ("量子化比較", "양자화 비교"),
    "runtime": ("ランタイム比較", "런타임 비교"),
    "experience": ("使用感の比較", "사용 경험 비교"),
    "first": ("初回実行", "첫 실행"),
    "warmup": ("ウォームアップ", "워밍업"),
    "short": ("短い質問", "짧은 질문"),
    "zh": ("中国語", "중국어"),
    "python": ("Python", "Python"),
    "retrieval": ("長文検索", "장문 검색"),
    "document": ("同一文書の速度比較", "동일 문서 속도 비교"),
    "soak": ("連続実行", "지속 실행"),
    "zero": ("ヒットなし", "적중 없음"),
    "hit": ("ヒットあり", "적중 있음"),
    "unknown": ("不明", "알 수 없음"),
}


def render(view, language="en"):
    index = {"ja": 0, "ko": 1}.get(language)
    lang = language if index is not None else "en"

    def t(value):
        if index is not None and value in _LABELS:
            return _LABELS[value][index]
        return _text(value)

    def status(value):
        kind = (
            "good"
            if value in {"pass", "complete", "done"}
            else "bad"
            if value in {"fail", "failed"}
            else "neutral"
        )
        return f'<span class="pill {kind}">{t(value)}</span>'

    def score(data):
        if not data["planned"]:
            return "—"
        detail = t("{judged} judged · {missing} missing · {timeouts} timed out").format(
            **{k: _text(data[k]) for k in ("judged", "missing", "timeouts")}
        )
        return (
            f"{_text(data['passed'])} / {_text(data['planned'])}<small>{detail}</small>"
        )

    def table(columns, rows):
        return _table([t(c) for c in columns], rows)

    def detail(label, data):
        return _details(t(label), _json(data))

    plan, configs = view["plan"], view["configs"]
    sides = [k for k in "AB" if k in configs]
    device = view["device"] or {}
    sections = []
    headings = [
        t("Measure"),
        *[f"<b>{k}</b> {_text(configs[k]['name'])}" for k in sides],
    ]
    rows = []
    for title, value in (
        (
            "First visible text after launch",
            lambda c: _number(c["first"]["ttft_s"], " s"),
        ),
        ("Short prompts · first text", lambda c: _number(c["short"]["ttft_s"], " s")),
        ("Short prompts · end to end", lambda c: _number(c["short"]["total_s"], " s")),
        ("Chinese · first answers", lambda c: score(c["zh"])),
        ("Python · first answers", lambda c: score(c["python"])),
        ("Peak system memory increase", lambda c: _gib(c["memory"]["peak_delta"])),
        (
            "Consecutive retrieval tiers from 8K",
            lambda c: _ctx(c["continuous_context"]),
        ),
        ("Goal assessment", lambda c: status(c["goals"]["status"])),
    ):
        rows.append([t(title), *[value(configs[k]) for k in sides]])
    summary = _table(headings, rows)
    notice = t(
        "First text excludes blank or thinking-only output. Short prompt timings use medians. "
        "A dash means evidence was unavailable. The host memory delta includes background activity."
    )
    summary += f"<p>{notice}</p>"
    comparison = view["comparison"]
    if comparison:
        paired = []
        for key, title in (("ttft_s", "First text"), ("total_s", "Total time")):
            pair = comparison["short"][key]
            paired.append(
                [
                    t(title),
                    _text(pair["count"]),
                    _number(pair["a_s"]),
                    _number(pair["b_s"]),
                    _number(pair["median_s"]),
                    t(pair["faster"] or "Inconclusive"),
                ]
            )
        section = table(
            ["Seconds", "Pairs", "A", "B", "Median B − A", "Faster"], paired
        )
        section += (
            "<p>"
            + t("Supported comparison")
            + " · "
            + t(comparison["attribution"]["effective"])
            + "</p>"
        )
        if comparison["attribution"]["reasons"]:
            section += (
                "<p>"
                + t(
                    "Strict attribution is unavailable. These timings describe the tested configurations."
                )
                + "</p>"
            )
        section += detail("Matched cases and attribution evidence", comparison)
        sections.append(("paired", t("Paired timings"), section))
    summary += detail(
        "Original recommendations and goal evidence",
        {
            "recommendations": view["recommendations"],
            "targets": plan.get("thresholds"),
            "goals": {k: configs[k]["goals"] for k in sides},
        },
    )
    sections.insert(0, ("overview", t("Overview"), summary))
    if plan.get("contexts"):
        tier_rows = []
        for ctx in plan["contexts"]:
            cells = [_ctx(ctx)]
            for side in sides:
                tier = configs[side]["retrieval"][str(ctx)]
                cells.append(
                    status(tier["status"])
                    + f"<small>{t('Length verified')} {_text(tier['verified'])} / 9"
                    f" · {t('Retrieved')} {_text(_ratio(tier))}</small>"
                    + detail("Evidence", tier)
                )
            tier_rows.append(cells)
        long = table(["Window", *sides], tier_rows)
        if plan.get("soak_at"):
            soak = []
            for side in sides:
                s = configs[side]["soak"]
                soak.append(
                    [
                        side,
                        status(s["status"]),
                        _number(s["elapsed_s"]),
                        _text(s["completed"]),
                        _text(_ratio(s)),
                        _text(s["tail_count"]),
                        detail("Evidence", s),
                    ]
                )
            long += table(
                [
                    "Sustained",
                    "Status",
                    "Seconds",
                    "In window",
                    "Correct",
                    "Late",
                    "Detail",
                ],
                soak,
            )
        sections.append(("long", t("Retrieval and stability"), long))
    rates = []
    resources = []
    for k in sides:
        for cache, stats in configs[k]["short"]["speeds"].items():
            rates.append(
                [
                    f"{k} · {t(cache)}",
                    _text(stats["count"]),
                    *[
                        _number(stats[key])
                        for key in (
                            "input_tps",
                            "prompt_tps",
                            "generation_tps",
                            "client_tps",
                        )
                    ],
                ]
            )
        m = configs[k]["memory"]
        resources.append(
            [
                k,
                _text(m["count"]),
                _gib(m["peak_delta"]),
                _gib(m["swap_baseline"]),
                _gib(m["swap_growth"]),
                _gib(m["swap_end"]),
                _text(m["gaps"]),
            ]
        )
    diagnostics = table(
        [
            "Cache · token/s",
            "N",
            "Uncached input",
            "MLX prompt",
            "Native decode",
            "Client",
        ],
        rates,
    )
    diagnostics += table(
        [
            "System",
            "Samples",
            "Peak increase",
            "Initial swap",
            "Swap increase",
            "Final swap",
            "Gaps",
        ],
        resources,
    )
    diagnostics += detail("Plan and preflight", plan) + detail(
        "Run diagnostics", configs
    )
    sections.append(("system", t("Speed and resources"), diagnostics))
    groups = defaultdict(list)
    for row in view["attempts"]:
        groups[row["phase"]].append(
            [
                _text(row["config"]),
                _text(row["case"]),
                _ctx(row["context"]),
                _text(row["round"]),
                _details(status(row["status"]), _json(row)),
            ]
        )
    cases = "".join(
        _details(
            t(phase) + f" · {len(items)} {t('attempts')}",
            table(["Model", "Case", "Window", "Round", "Evidence"], items),
        )
        for phase, items in groups.items()
    )
    cases += detail("Events", view["events"]) + detail("Samples", view["samples"])
    sections.append(("cases", t("Case evidence"), cases))
    links = "".join(f'<a href="#{key}">{title}</a>' for key, title, value in sections)
    articles = "".join(
        f'<article id="{key}"><h2>{title}</h2>{value}</article>'
        for key, title, value in sections
    )
    notice = (
        '<span class="notice">' + t("Synthetic demo · no hardware score") + "</span>"
        if view["synthetic"]
        else ""
    )
    privacy = t(
        "Includes retained answers"
        if any("raw" in r for r in view["attempts"])
        else "Raw answers hidden"
    )
    return f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LocalBench · {_text(view["run"])}</title><style>{_STYLE}</style></head>
<body><header><div class="brand"><strong><span class="mark">▂▅▇</span> LocalBench</strong>{notice}</div>
<h1>{t("Classic benchmark")} · {t(plan["preset"])}</h1>
<div class="meta">{status(view["status"])} <span>{_text(device.get("chip"))}</span>
<span>{_text(device.get("os"))}</span><span>{t("Seed")} {_text(plan.get("seed"))}</span>
<span>{privacy}</span></div><nav>{links}</nav></header><main>{articles}</main>
<footer>LocalBench · {t("Offline report")} · {_text(view["run"])} · v{_text(plan.get("version"))}</footer>
</body></html>"""
