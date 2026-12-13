"""Versioned built-in questions. Prompts and reference answers stay in memory."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable

VERSION = "1"
LICENSE = "NOASSERTION"
OUTPUT_RESERVE = 256

_SHORT = {
    "first": "用一句话介绍月相是怎样形成的。",
    "warmup": "简述把一本书放回书架前如何分类。",
    "short-01": "请用三句话向小学生解释什么是潮汐。",
    "short-02": "为周六的社区读书会拟一条不超过四十字的邀请短信。",
    "short-03": "列出整理工作台的三个步骤，每步只写一句话。",
    "short-04": "在纸质地图和电子地图之间选择时，应考虑哪些因素？简要列举三项。",
    "short-05": "将‘大雨未停，活动延期，时间另行通知’改写成一段语气礼貌的公告。",
}
_DEMO_TEXT = {
    "first": "随着月球绕地球运动，我们看见的受光部分不断变化，便有了月相。",
    "warmup": "先按书脊上的分类号找到对应书架，再按索书号顺序放回。",
    "short-01": "海水有时涨高，有时退低。这个现象叫潮汐。它主要与月球和太阳的引力有关。",
    "short-02": "本周六社区读书会，欢迎带上喜欢的书，来聊聊阅读心得！",
    "short-03": "清空台面。按用途分类。将常用品放在手边。",
    "short-04": "考虑供电条件、路线更新频率和所需的地图范围。",
    "short-05": "因大雨持续，活动将延期举行，新时间另行通知。感谢理解！",
}

# One unambiguous reference per item. Structured responses use exact keys and types.
_ZH = [
    # 提取
    ("会议从周二14点改至周三9点，会议室仍为B2。day为周一至周日之一，hour为0至23的整数，room为字符串。",
     {"day": "周三", "hour": 9, "room": "B2"}),
    ("车票：G42，南京南→北京南，07:03发，10:26到。train为车次，arrival为到达时间，均为原文字符串。",
     {"train": "G42", "arrival": "10:26"}),
    ("东库有纸箱12个，西库有纸箱7个。只提取西库信息。store为仓库名称字符串，count为整数。",
     {"store": "西库", "count": 7}),
    ("订单K8旧地址为青路9号，已改为明路2号。新地址是？ A. 明路9号 B. 青路9号 C. 明路2号 D. 青路2号", "C"),
    ("海拔120米，气温零下3摄氏度，风力2级。temperature为带正负含义的摄氏度整数，wind为风力等级整数。",
     {"temperature": -3, "wind": 2}),
    # 条件推理
    ("满100元减20元，折后满90元包邮。原价105元的订单能包邮吗？ A. 能 B. 不能", "B"),
    ("若甲出席则乙出席；若乙出席则丙出席。已知丙缺席。哪个结论必然成立？ A. 甲缺席 B. 乙出席 C. 甲出席", "A"),
    ("闸机规则为持票且已实名，两项缺一不可。小方已实名但未购票。allow为是否放行的JSON布尔值。",
     {"allow": False}),
    ("有红、黄、蓝三盒。黄比红重，蓝比黄轻但比红重。第二重的是？ A. 红 B. 黄 C. 蓝", "C"),
    ("灯初始关闭。每按一次切换开关，按了11次。on为灯最终是否亮的JSON布尔值。", {"on": True}),
    # 指令遵循
    ("依次读取 4、1、6、3、4，删除奇数，保留顺序和重复项。values为整数数组。", {"values": [4, 6, 4]}),
    ("取“白云”和“松林”各自末字，按原词顺序拼接，不加分隔符。text为字符串。", {"text": "云林"}),
    ("把输入字符串 aB7c 的字母大小写互换，数字不变。text为字符串。", {"text": "Ab7C"}),
    ("按长度从短到长排列“星河、松、落日时”，不更改词语。words为字符串数组。",
     {"words": ["松", "星河", "落日时"]}),
    ("把 12、3、18 按原顺序写成两位十进制数，不足补前导零，中间用半角连字符连接。code为字符串。",
     {"code": "12-03-18"}),
    # 跨段阅读
    ("公告一：研讨会在北楼，讲座在南楼。\n公告二：因检修，北楼的活动一律移至西楼，其他不变。"
     "\n研讨会现在在哪？ A. 南楼 B. 西楼 C. 北楼", "B"),
    ("清单：李明借了《山》，王欣借了《海》。\n记录：《海》已于周五归还，《山》尚未归还。"
     "\n谁还没还书？ A. 王欣 B. 两人都没还 C. 李明", "C"),
    ("线路表：甲线到湖边，乙线到车站。\n通知：到车站的线路今日提前两小时收班。"
     "\n哪条线明确提前收班？ A. 乙线 B. 甲线 C. 都没有", "A"),
    ("日程：展览原定周一开幕，连续三天，每天开放。\n更新：开幕推迟一天，展期长度不变。"
     "\nend为更新后最后一个开放日的字符串（周一至周日之一）。", {"end": "周四"}),
    ("入库：甲批8件，乙批12件。\n出库：甲批发出一半，乙批发出3件，此外没有变动。"
     "\nleft为当前总库存的整数件数。", {"left": 13}),
]
_ZH_GROUPS = ("提取", "条件推理", "指令遵循", "跨段阅读")

# Each example contains positional arguments and an expected result. Only the
# arguments cross into the judge container. Reference results stay with the parent.
_PY = [
    ("dedupe_keep_first(xs)", "将整数列表按首次出现顺序去重。例：[3,1,3,2] 返回 [3,1,2]。",
     [(([3, 1, 3, 2],), [3, 1, 2]), (([],), []), (([-1, 0, -1],), [-1, 0]), (([4, 4, 4],), [4])]),
    ("rotate_left(xs, n)", "将整数列表向左循环移动非负整数 n 位。空列表返回空列表。",
     [(([1, 2, 3], 1), [2, 3, 1]), (([2, 4], 5), [4, 2]), (([], 8), []), (([0], 0), [0])]),
    ("reverse_words(s)", "按空白字符拆分字符串并颠倒单词顺序，以单个空格连接。忽略首尾空白。",
     [(("a  b c",), "c b a"), ((" \t",), ""), ((" 山\n海  ",), "海 山"), (("",), "")]),
    ("first_unique(s)", "返回字符串中第一个只出现一次的字符，若没有则返回空字符串。区分大小写。",
     [(("abac",), "b"), (("Aa",), "A"), (("星星河",), "河"), (("aabb",), ""), (("",), "")]),
    ("count_words(words)", "给定字符串列表，返回以原字符串为键、出现次数为整数值的字典。",
     [((["a", "b", "a"],), {"a": 2, "b": 1}), (([],), {}), ((["A", "a", ""],), {"A": 1, "a": 1, "": 1})]),
    ("merge_counts(a, b)", "合并两个字符串到整数的字典，重叠键的值相加，保留值为零的键。",
     [(({"x": 3}, {"x": -3, "y": 2}), {"x": 0, "y": 2}), (({}, {}), {}), (({"a": -1}, {}), {"a": -1})]),
    ("clamp(x, low, high)", "三个参数为整数，low 不大于 high。返回将 x 限制在闭区间 [low,high] 内的整数。",
     [((3, 1, 5), 3), ((-5, 0, 7), 0), ((10, -3, 9), 9), ((2, 1, 1), 1), ((0, -2, 0), 0)]),
    ("chunk(xs, n)", "将整数列表从头分成长度为 n 的列表，保留最后的不足一组。n 为整数，n<=0 或列表为空时返回 []。",
     [(([1, 2, 3], 2), [[1, 2], [3]]), (([], 1), []), (([5], 0), []), (([5], -2), []), (([1, 2], 2), [[1, 2]])]),
    ("longest_run(xs)", "返回整数列表中相邻相同元素构成的最长连续段的长度。空列表返回0。",
     [(([1, 1, 2, 2, 2, 1],), 3), (([],), 0), (([1],), 1), (([1, 2, 1],), 1), (([-1, -1],), 2)]),
    ("two_sum_exists(xs, target)", "整数列表中是否存在两个不同位置上的数之和等于整数 target？返回布尔值。",
     [(([1, 4, 7], 8), True), (([2], 4), False), (([-1, -1], -2), True), (([], 0), False), (([2, 8], 7), False)]),
]
_PY_GROUPS = ("列表", "字符串", "字典", "边界", "简单算法")


def _fixed_cases() -> dict:
    cases = {key: {"prompt": prompt, "expected": _DEMO_TEXT[key], "format": "text", "group": "短测"}
             for key, prompt in _SHORT.items()}
    for i, (prompt, answer) in enumerate(_ZH):
        structured = isinstance(answer, dict)
        rule = ("只输出一个JSON对象，必须恰好包含指定字段，禁止重复键、说明和代码块。" if structured
                else "只输出正确选项的一个大写字母，不加标点或说明。")
        cases[f"zh-{i+1:02}"] = {
            "prompt": prompt + "\n" + rule,
            "expected": json.dumps(answer, ensure_ascii=False) if structured else answer,
            "format": "json" if structured else "choice", "group": _ZH_GROUPS[i // 5],
        }
    for i, (signature, task, _) in enumerate(_PY):
        cases[f"python-{i+1:02}"] = {
            "prompt": (f"用 Python 3 实现纯函数 def {signature}:\n{task}\n"
                       "不得导入、打印、修改输入或使用全局状态。只输出该函数的裸源码或单一 python 代码块。"),
            "expected": "", "format": "python", "group": _PY_GROUPS[i // 2],
        }
    return cases


_FIXED = _fixed_cases()


def python_cases(case_id: str) -> tuple[str, list]:
    if case_id not in _FIXED or _FIXED[case_id]["format"] != "python":
        raise ValueError("unknown built-in Python case")
    signature, _, cases = _PY[int(case_id[-2:]) - 1]
    return signature, cases


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def catalog() -> list[dict]:
    """No question text or answer key in the persisted manifest."""
    result = []
    for case_id in [*_FIXED, *(f"retrieval-{i:02}" for i in range(1, 10)), *(f"document-{i:02}" for i in range(1, 4)), "soak"]:
        suite = case_id.split("-")[0]
        item = _FIXED.get(case_id)
        payload = {"id": case_id, "item": item, "generator": VERSION}
        if suite == "python":
            payload["tests"] = python_cases(case_id)
        if not item:
            # Include actual generator output so changing a template changes its version.
            payload["example"] = question("soak-000001" if suite == "soak" else case_id, 0, 8192, len)["digest"]
        digest = _digest(json.dumps(payload, sort_keys=True))
        result.append({"id": case_id, "suite": suite, "digest": digest,
                       "version": f"{VERSION}.{digest[:12]}", "license": LICENSE, "grader": f"localbench-{VERSION}",
                       "group": item["group"] if item else "检索"})
    return result


def _retrieval(case_id: str, seed: int, context: int, count: Callable | None) -> dict:
    """Size a fresh document with the actual chat template, without sampling a model."""
    if not re.fullmatch(r"(?:retrieval-0[1-9]|document-0[1-3]|soak-[0-9]{6,})", case_id):
        raise ValueError("unknown case id")
    if context < 1024 or context > 2**20:
        raise ValueError("unsupported context size")
    index = int(case_id.split("-")[1]) - 1
    if index < 0:
        raise ValueError("invalid soak case")
    pct = (10, 50, 90)[(index // 3 if case_id.startswith("retrieval") else index) % 3]
    key = _digest(f"{VERSION}|{seed}|{case_id}|{context}")
    needle, answer = key[12:24], key[24:36]
    prefix = f"{key[:12]} 库存清单。以下每条记录含货号和校验码。\n"
    suffix = f"请仅输出货号 {needle} 对应的十二位校验码，禁止说明或标点。"
    target = f"货号 {needle} 校验码 {answer}\n"
    rows = []
    budget = context - OUTPUT_RESERVE
    n = max(1, budget // len(target))
    # Calibrate with complete rows to keep the target well inside the material.
    # Bound the iteration count and size even if the tokenizer silently clips.
    best = None
    for _ in range(10):
        while len(rows) < n:
            noise = _digest(f"{key}/{len(rows)}")
            while needle in noise or answer in noise:
                noise = _digest(noise)
            rows.append(f"货号 {noise[:12]} 校验码 {noise[12:24]}\n")
        slot = round(n * pct / 100)
        prompt = prefix + "".join(rows[:slot]) + target + "".join(rows[slot:n]) + suffix
        tokens = count(prompt) if count is not None else None
        if count is not None and (type(tokens) is not int or tokens <= 0):
            raise ValueError("invalid tokenizer count")
        if best is None or (tokens <= budget and (best[1] > budget or tokens > best[1])):
            best = (prompt, tokens)
        if count is None or 98 * budget <= tokens * 100 <= 100 * budget:
            break
        adjusted = min(budget // 3, max(1, round(n * budget * .99 / tokens)))
        if adjusted == n:
            break
        n = adjusted
    return {"prompt": best[0], "expected": answer, "format": "value",
            "position": pct, "input_tokens": best[1], "group": "检索"}


def question(case_id: str, seed: int, context: int = 8192, count: Callable | None = None) -> dict:
    if case_id in _FIXED:
        item = {**_FIXED[case_id], "input_tokens": None}
    elif case_id.startswith("document-"):
        # A shared UTF-8 budget leaves room for both templates without adapting
        # the bytes to either tokenizer. Length evidence is still required.
        item = _retrieval(case_id, seed, context - 512, lambda text: len(text.encode("utf8")))
        item["input_tokens"] = count(item["prompt"]) if count else None
        item["group"] = "同文档"
    else:
        item = _retrieval(case_id, seed, context, count)
    return {**item, "id": case_id, "digest": _digest(item["prompt"])}


def verify_length(question: dict, final: dict, context: int) -> str:
    """A correct answer by itself provides no evidence of complete ingestion."""
    maximum = final.get("max_context")
    if type(maximum) is int and maximum < context:
        return "na"
    total, measured = question.get("input_tokens"), final.get("prompt_eval_count")
    effective = final.get("context")
    if (type(total) is int and type(measured) is int and measured == total
            and type(effective) is int and effective >= context and final.get("truncated") is False
            and 0 < total <= context - OUTPUT_RESERVE
            and (question.get("id", "").startswith("document-")
                 or 98 * (context - OUTPUT_RESERVE) <= total * 100)):
        return "verified"
    return "unverified"


def _object(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate field")
    return data


def _reject_constant(value):
    raise ValueError("non-JSON number")


def equal_result(result, expected) -> bool:
    """Keep False, 0, 0.0 and '0' distinct, including in nested results."""
    if type(result) is not type(expected):
        return False
    if isinstance(result, dict):
        return result.keys() == expected.keys() and all(equal_result(result[k], v) for k, v in expected.items())
    if isinstance(result, list):
        return len(result) == len(expected) and all(equal_result(a, b) for a, b in zip(result, expected))
    return result == expected


def grade(question: dict, text: str) -> dict:
    kind = question["format"]
    if kind == "python":
        raise ValueError("Python requires an isolated judge")
    expected, answer = question["expected"], text.strip()
    fields = []
    if kind == "json":
        reference = json.loads(expected)
        try:
            obj = json.loads(answer, object_pairs_hook=_object, parse_constant=_reject_constant)
            if not isinstance(obj, dict):
                raise ValueError("not an object")
        except (ValueError, RecursionError):
            return {"status": "fail", "reason": "invalid_json", "fields": []}
        # Do not leak unexpected field names into events or reports.
        fields = [key for key, value in reference.items() if not equal_result(obj.get(key), value)]
        if obj.keys() - reference.keys():
            fields.append("<extra>")
        ok = not fields
    else:
        ok = bool(answer) if kind == "text" else answer == expected
    return {"status": "pass" if ok else "fail", "reason": "ok" if ok else "wrong_answer", "fields": fields}
