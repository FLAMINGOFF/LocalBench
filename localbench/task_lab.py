"""Paired probes, compact document tasks, local retrieval and multimodal signals."""

from __future__ import annotations

import base64
import difflib
import io
import math
import re
import struct
import wave
from collections import Counter
from pathlib import PurePosixPath

from .parallel_text import cases as parallel_cases


def _patch(before, after):
    return "".join(
        line
        for path, source in before.items()
        for line in difflib.unified_diff(
            source.splitlines(True), after[path].splitlines(True), "a/" + path, "b/" + path
        )
    )


def apply_patch(files, patch):
    """Strict unified diff in memory only. Validate every hunk offset and context."""
    if (
        not isinstance(patch, str)
        or len(patch) > 131072
        or not isinstance(files, dict)
        or not files
        or len(files) > 128
    ):
        raise ValueError("invalid patch")
    lines = patch.splitlines()
    if lines and lines[0] in ("```diff", "```patch", "```") and lines[-1] == "```":
        lines = lines[1:-1]
    result = dict(files)
    changed = set()
    i = 0
    while i < len(lines):
        if lines[i].startswith(("diff --git ", "index ")):
            i += 1
            continue
        if not lines[i].startswith("--- a/") or i + 1 >= len(lines):
            raise ValueError("expected unified diff headers")
        path = lines[i][6:]
        if (
            path not in files
            or path in changed
            or lines[i + 1] != "+++ b/" + path
            or not path
            or PurePosixPath(path).is_absolute()
            or ".." in path.split("/")
            or "\\" in path
        ):
            raise ValueError("bad patch path")
        old = files[path].splitlines()
        out = []
        prior = 0
        i += 2
        hunks = 0
        while i < len(lines) and lines[i].startswith("@@"):
            h = re.fullmatch(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@.*", lines[i])
            if not h:
                raise ValueError("bad hunk")
            a, n, b, m = map(int, h.groups(default="1"))
            start = a - int(n > 0)
            if not prior <= start <= len(old) or start + n > len(old):
                raise ValueError("invalid hunk offset")
            out.extend(old[prior:start])
            if b - int(m > 0) != len(out):
                raise ValueError("invalid output offset")
            prior = start
            i += 1
            added = deleted = 0
            while deleted < n or added < m:
                if i >= len(lines) or not lines[i] or lines[i][0] not in " +-":
                    raise ValueError("short hunk")
                mode, text = lines[i][0], lines[i][1:]
                if mode != "+":
                    if prior >= len(old) or old[prior] != text:
                        raise ValueError("context mismatch")
                    prior += 1
                    deleted += 1
                if mode != "-":
                    out.append(text)
                    added += 1
                i += 1
            if deleted != n or added != m:
                raise ValueError("bad hunk size")
            hunks += 1
        if not hunks:
            raise ValueError("missing hunk")
        result[path] = "\n".join(out + old[prior:]) + "\n"
        changed.add(path)
    if not changed:
        raise ValueError("empty patch")
    return result


def _engineering(r, level, zh):
    old, new = r.sample(range(10, 100), 2)
    key = r.choice(["batch", "window", "quota", "pages", "retry"])
    if level == "easy":
        initial = {"defaults.py": f"{key.upper()} = {old}\n", "settings.json": f'{{"{key}": {old}}}\n'}
        target = {p: s.replace(str(old), str(new)) for p, s in initial.items()}
        issue = (
            f"将 {key} 的默认值从 {old} 同步更新到 {new}。"
            if zh
            else f"Update the {key} default from {old} to {new} everywhere."
        )
    elif level == "medium":
        initial = {
            "limits.py": f"def accepts(n):\n    return n < {old}\n",
            "checks.py": f"from limits import accepts\nassert not accepts({old})\n",
        }
        target = {
            "limits.py": initial["limits.py"].replace("<", "<="),
            "checks.py": initial["checks.py"].replace("not ", ""),
        }
        issue = (
            f"上限 {old} 应包含边界。调整比较符和边界断言。"
            if zh
            else f"The upper limit {old} is inclusive. Fix the operator and boundary assertion."
        )
    else:
        initial = {
            "schema.py": f"def {key}_v{old}(x):\n    return str(x)\n",
            "render.py": f"from schema import {key}_v{old}\nresult = {key}_v{old}(42)\n",
            "api.txt": f"export {key}_v{old}\n",
        }
        target = {p: s.replace(f"_v{old}", f"_v{new}") for p, s in initial.items()}
        issue = (
            f"将 {key}_v{old} 重命名为 {key}_v{new}，更新调用者和导出清单。"
            if zh
            else f"Rename {key}_v{old} to {key}_v{new}, including callers and exports."
        )
    rule = (
        "只返回统一 diff，路径以 a/ 和 b/ 开头，不要调整其他格式。"
        if zh
        else "Return only a unified diff with a/ and b/ paths. Preserve all other formatting."
    )
    return dict(
        prompt=issue + "\n" + rule + "\n" + "\n".join(f"--- {p}\n{s}" for p, s in initial.items()),
        files=initial,
        expected=_patch(initial, target),
        rubric="patch",
    )


def patch_score(case, text):
    """A strict final-tree match, deliberately independent of hunk grouping."""
    if not case.get("files"):
        same = case["expected"].strip() == text.strip()
        return same, dict(patch_reference_match=same, patch_applied=False)
    try:
        expected = apply_patch(case["files"], case["expected"])
        proposed = apply_patch(case["files"], text)
    except ValueError:
        return False, dict(patch_applied=False)
    return proposed == expected, dict(
        patch_applied=True,
        patch_reference_match=proposed == expected,
        modified_files=sum(v != proposed[k] for k, v in case["files"].items()),
    )


def ranking(ids, relevance, k):
    relevant = {key: v for key, v in relevance.items() if v > 0}
    if not relevant:
        raise ValueError("query has no relevant documents")
    top = ids[:k]
    hits = [i for i, x in enumerate(top, 1) if x in relevant]

    def dcg(scores):
        return sum(value / math.log2(i + 2) for i, value in enumerate(scores))

    ideal = dcg(sorted(relevant.values(), reverse=True)[:k])
    return dict(
        recall_at_k=len(hits) / len(relevant),
        mrr=1 / hits[0] if hits else 0.0,
        ndcg=dcg([relevance.get(x, 0) for x in top]) / ideal,
        k=k,
    )


def _lexical(query, documents):
    """BM25 over local snippets. CJK characters and Latin terms are indexed."""

    def terms(s):
        return re.findall(r"[a-z0-9]+|[\u3400-\u9fff]", s.casefold())

    docs = {k: Counter(terms(t)) for k, t in documents.items()}
    sizes = {k: sum(v.values()) for k, v in docs.items()}
    avg = sum(sizes.values()) / len(sizes) or 1
    df = Counter(t for doc in docs.values() for t in doc)
    weights = {t: math.log(1 + (len(docs) - df[t] + 0.5) / (df[t] + 0.5)) for t in set(terms(query))}

    def score(key):
        tf = docs[key]
        return sum(
            w * tf[t] * 2.2 / (tf[t] + 1.2 * (0.25 + 0.75 * sizes[key] / avg)) for t, w in weights.items()
        )

    return sorted(docs, key=score, reverse=True)


def _rag(r, level, zh):
    primary, secondary = r.sample(range(100, 990), 2)
    year = 2020 + r.randrange(10)
    names = r.sample(range(100, 999), 10)
    docs = {}
    where = {}
    for i, n in enumerate(names):
        key = f"D{r.randrange(1000, 9999)}-{i}"
        location = primary if i == 0 else secondary if i == 1 else n + 1000
        where[location] = (key, n)
        docs[key] = (
            f"{year} 年，站点 {location} 的储备量为 {n}。"
            if zh
            else f"Station {location} logged reserve {n} for {year}."
        )
    docs["D-old"] = (
        f"{year - 1} 年，站点 {primary} 的储备量为 0。"
        if zh
        else f"Station {primary} logged reserve 0 for {year - 1}."
    )
    keys = [where[primary][0]]
    value = where[primary][1]
    if level == "easy":
        query = (
            f"{year} 年站点 {primary} 的储备量是多少？"
            if zh
            else f"What was the reserve of station {primary} for {year}?"
        )
    else:
        left, right = where[primary][1], where[secondary][1]
        value = left + right if level == "medium" else abs(left - right)
        keys.append(where[secondary][0])
        op = (
            ("总和" if level == "medium" else "绝对差")
            if zh
            else ("sum" if level == "medium" else "absolute difference")
        )
        query = (
            f"{year} 年站点 {primary} 与 {secondary} 的储备量{op}是多少？"
            if zh
            else f"What is the {op} of reserves of stations {primary} and {secondary} for {year}?"
        )
    ids = list(docs)
    r.shuffle(ids)
    matches = _lexical(query, {k: docs[k] for k in ids})
    rule = (
        "只输出 JSON，answer 为整数，sources 为支持结论的文档 ID 数组。"
        if zh
        else "Only JSON with integer answer and sources, an array of supporting document IDs."
    )
    return dict(
        prompt=query + "\n" + rule + "\n" + "\n".join(f"[{k}] {docs[k]}" for k in matches[:4]),
        expected={"answer": value, "sources": keys},
        rubric="rag",
        retrieval=ranking(matches, dict.fromkeys(keys, 1), 4),
    )


def _probe(r, level, zh, contamination):
    a, b = r.sample(range(15, 95), 2)
    change = r.randint(2, 9)

    def question(x):
        if level == "easy":
            return (
                (
                    f"盒中有 {x} 件，另加 {b} 件，一共有几件？"
                    if zh
                    else f"A box holds {x} parts. Add {b}. How many now?"
                ),
                x + b,
            )
        if level == "medium":
            return (
                (
                    f"球棒和球共 {x + 2 * b} 元，球棒比球贵 {x} 元。球多少钱？"
                    if zh
                    else f"A bat and a ball cost {x + 2 * b} in total. The bat costs {x} more. What does the ball cost?"
                ),
                b,
            )
        return (
            (
                f"有 {x} 个头和 {2 * x + 2 * b} 条腿，只有鸡与兔。有多少只鸡？"
                if zh
                else f"A pen holds only chickens and rabbits with {x} heads and {2 * x + 2 * b} legs. How many chickens?"
            ),
            x - b,
        )

    if level == "hard":
        a += b
    p, v = question(a)
    if contamination:
        if level == "medium":
            b += change
        other, answer = question(a + change)
    else:
        other = (
            (f"把 {b} 加到 {a} 上，结果是几？" if zh else f"Find {b} plus {a}.")
            if level == "easy"
            else (
                f"两件商品价格相差 {a} 元，合计 {a + 2 * b} 元。较便宜的一件多少钱？"
                if zh
                else f"Two items differ in price by {a}, with a combined cost of {a + 2 * b}. Find the cheaper price."
            )
            if level == "medium"
            else (
                f"{2 * a + 2 * b} 条腿属于 {a} 只鸡和兔。两条腿的动物有多少只？"
                if zh
                else f"There are {2 * a + 2 * b} legs on {a} chickens and rabbits. How many two-legged animals?"
            )
        )
        answer = v
    suffix = "只写整数。" if zh else " Only the integer."
    return dict(
        prompt=p + suffix, expected=v, rubric="number", probe=dict(prompt=other + suffix, expected=answer)
    )


def _audio(r, level, zh):
    slots = r.randint(4, 8)
    tones = [r.choice((330, 880)) for _ in range(slots)]
    ms = r.randint(155, 285)
    a, b = sorted(r.sample(range(slots), 2))
    if level == "easy":
        v = int(tones[a] > 500)
        rule = (
            f"第 {a + 1} 个音是高音吗？高音写 1，否则写 0。"
            if zh
            else f"Is tone {a + 1} high? Give 1 for high and 0 for low."
        )
    elif level == "medium":
        v = sum(t > 500 for t in tones[a : b + 1])
        rule = (
            f"第 {a + 1} 至 {b + 1} 个音中有几个高音？"
            if zh
            else f"Count high tones in positions {a + 1} through {b + 1} inclusive."
        )
    else:
        v = sum(t != u for t, u in zip(tones, tones[1:]))
        rule = (
            "相邻音高变化了几次？" if zh else "How many times does the pitch change between adjacent tones?"
        )
    info = (
        f"音频中有 {slots} 个音，每个长 {ms} 毫秒，编号从 1 开始，高音 880Hz，低音 330Hz。只写整数。"
        if zh
        else f"Listen to {slots} tones of {ms} ms each, indexed from 1. High is 880 Hz, low is 330 Hz. Only an integer."
    )
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wavefile:
        wavefile.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        for f in tones:
            n = ms * 16
            data = [
                int(15000 * math.sin(2 * math.pi * f * i / 16000) * min(1, i / 80, (n - 1 - i) / 80))
                for i in range(n)
            ]
            wavefile.writeframes(struct.pack(f"<{n}h", *data) + bytes(3200))
    return dict(
        prompt=info + rule,
        audio=base64.b64encode(buf.getvalue()).decode("ascii"),
        expected=v,
        rubric="number",
    )


def _visual(r, level, zh, png, video):
    colors = r.sample(["blue", "red", "green", "orange"], 4)
    if video:
        delay = r.randint(125, 750)
        path = r.sample(range(16), 4)
        frames = []
        for cell in path:
            x, y = 24 + 92 * (cell % 4), 24 + 92 * (cell // 4)
            frames.append(png([(colors[0], x, y, 58, 58, True), (colors[1], 175, 175, 34, 34, False)]))
        p = (
            f"四帧按时间排序，间隔 {delay} 毫秒。圆点在一个 4×4 网格内移动。行列从左上角 1 开始。"
            if zh
            else f"Four frames are in time order, {delay} ms apart. The dot moves across a 4 by 4 grid. Index rows and columns from 1 at top left. "
        )
        if level == "easy":
            p += "最后一帧圆点在第几列？" if zh else "Which column contains the dot in the last frame?"
            answer = path[-1] % 4 + 1
        elif level == "medium":
            p += (
                "与上一帧相比，圆点向右移动了几次？"
                if zh
                else "How many transitions move the dot to a column farther right?"
            )
            answer = sum(b % 4 > a % 4 for a, b in zip(path, path[1:]))
        else:
            p += (
                "首尾位置相距多少格曼哈顿距离？"
                if zh
                else "What is the Manhattan distance from first to final cell?"
            )
            answer = abs(path[0] % 4 - path[-1] % 4) + abs(path[0] // 4 - path[-1] // 4)
    else:
        heights = r.sample(range(2, 12), 4)
        frames = [
            png(
                [("blue", 12, 331, 360, 3, False)]
                + [
                    (color, 24 + i * 88, 330 - 26 * h, 66, 26 * h, False)
                    for i, (color, h) in enumerate(zip(colors, heights))
                ]
            )
        ]
        names = (
            dict(zip(["blue", "red", "green", "orange"], ["蓝", "红", "绿", "橙"]))
            if zh
            else {k: k for k in colors}
        )
        label, other = names[colors[0]], names[colors[2]]
        unit = r.randrange(2, 100)
        p = (
            f"柱状图从零开始。第一个柱（{label}色）代表 {heights[0] * unit}。"
            if zh
            else f"The bar chart starts at zero. Bar 1 ({label}) represents {heights[0] * unit}. "
        )
        if level == "easy":
            p += "最高的柱从左数第几？" if zh else "What is the tallest bar's index from 1 on the left?"
            answer = heights.index(max(heights)) + 1
        elif level == "medium":
            p += f"{other}色柱的值是多少？" if zh else f"What value does the {other} bar represent?"
            answer = heights[2] * unit
        else:
            p += (
                "最高与最低柱的数值差是多少？"
                if zh
                else "How much larger is the tallest value than the smallest?"
            )
            answer = (max(heights) - min(heights)) * unit
    return dict(
        prompt=p + ("只输出整数。" if zh else " Only the integer."),
        images=frames,
        expected=answer,
        rubric="number",
    )


def _document(r, level, zh, table):
    a, b, c = r.sample(range(12, 100), 3)
    qty = r.randint(2, 9)
    if table:
        prompt = "|SKU|unit|qty|\n|---|---:|---:|\n" + f"|A|{a}|{qty}|\n|B|{b}|2|\n|C|{c}|3|\n"
        if level == "easy":
            q = "货号 B 单价是多少？" if zh else "What is the unit price of B?"
            answer = b
        elif level == "medium":
            q = "货号 A 的金额是多少？" if zh else "What is the subtotal for A?"
            answer = a * qty
        else:
            q = "找出总价最高的一行，只输出该行总价。" if zh else "Give the largest row subtotal."
            answer = max(a * qty, b * 2, c * 3)
    else:
        prompt = (
            f"报销单 {a}{c}\n初稿：{qty} 件，单价 {a} 元，运费 {b} 元。\n"
            f"更正：退回一件，另有 {c} 元附加费。政策：运费不报销，附加费可报销。\n"
            if zh
            else f"Claim {a}{c}\nDraft: {qty} items at {a} each, shipping {b}.\n"
            f"Amendment: one item returned, surcharge {c}. Policy: shipping excluded, surcharge covered.\n"
        )
        q, answer = {
            "easy": ("运费是多少？" if zh else "Shipping amount?", b),
            "medium": (
                "退货后仅商品总价为多少？" if zh else "Cost of goods only after return?",
                (qty - 1) * a,
            ),
            "hard": ("最终报销金额是多少？" if zh else "Final reimbursable amount?", (qty - 1) * a + c),
        }[level]
    return dict(
        prompt=prompt + q + ("只写整数。" if zh else " Only an integer."), expected=answer, rubric="number"
    )


def generate(suite, rng, png):
    if suite == "bilingual":
        yield from parallel_cases()
        return
    i = 0
    while True:
        zh = i % 2 == 1
        level = ("easy", "medium", "hard")[(i // 2) % 3]
        if suite == "engineering":
            item = _engineering(rng, level, zh)
        elif suite in ("consistency", "contamination"):
            item = _probe(rng, level, zh, suite == "contamination")
        elif suite == "rag":
            item = _rag(rng, level, zh)
        elif suite == "audio":
            item = _audio(rng, level, zh)
        elif suite in ("chart", "video"):
            item = _visual(rng, level, zh, png, suite == "video")
        elif suite in ("document", "table"):
            item = _document(rng, level, zh, suite == "table")
        else:
            raise ValueError("unknown task")
        item.update(language="zh" if zh else "en", difficulty=level)
        yield item
        i += 1
