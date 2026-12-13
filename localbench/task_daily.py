"""Original practical tasks. Authored wording and generated variants are labelled separately."""

import base64
import itertools
import random
import secrets

from . import tasks
from .task_harness import _lines, digest, new_folder, write

CATEGORIES = (
    "writing",
    "translation",
    "office",
    "programming",
    "documents",
    "knowledge",
    "agent",
    "memory",
    "data",
    "multimodal",
)


def _item(category, language, prompt, expected, note, rubric="exact", **extra):
    return dict(
        prompt=prompt,
        expected=expected,
        rubric=rubric,
        explanation=note,
        language=language,
        source_type="authored",
        family=category,
        **extra,
    )


# Original letters and notices. The key is a sample acceptable response, not a required string.
_WRITING = [
    (
        "zh",
        "给报名读书会的邻居写一条短信。周五的活动从社区中心换到了北馆二楼，时间仍是晚上七点。提醒带书，不要杜撰变更原因。",
        "周五晚七点的读书会改在北馆二楼，时间不变。记得带上书，到时见！",
        "保留日期、时间、新地点和带书四项信息，不虚构原因。",
    ),
    (
        "zh",
        "把下面的内部记录改写成给顾客的两句话，避免把责任推给个人。包裹提前标记为已发出，实际还在仓内，明天中午前更新状态。",
        "抱歉，您的包裹仍在仓内，发货状态显示有误。我们会在明天中午前更新状态。",
        "说明状态错误和更新时间，不能承诺明天已经送达。",
    ),
    (
        "zh",
        "向合作者礼貌拒绝周三上午的讨论，并提议周四 14 点或周五 10 点。不要编造日程冲突的详情。",
        "谢谢邀请，周三上午我无法参加。我们能否改到周四 14 点或周五 10 点？",
        "须明确拒绝原时间、给出两个替代时间，语气礼貌。",
    ),
    (
        "zh",
        "用一句简洁的展签文字介绍这件物品。旧港口仓库使用的木制计数牌，年代不详，刻痕按五个一组排列。",
        "这块年代不详的木制计数牌来自旧港口仓库，牌面刻痕以五个为一组。",
        "保留来源、材料和刻痕分组，不猜测年代。",
    ),
    (
        "en",
        "Write a subject and two-sentence update to a client. The draft is ready. Legal review is pending with no ETA. Ask whether the client's billing contact changed.",
        "Subject: Draft ready for review\nThe draft is ready, and we are awaiting legal review with no confirmed date. Has your billing contact changed?",
        "Include a subject, status and contact question. Do not promise a date.",
    ),
    (
        "en",
        "Rewrite this note for a volunteer in plain English. 'Completion of the accessibility checklist is a prerequisite for opening the venue.' Keep it to one short sentence.",
        "Finish the accessibility checklist before opening the venue.",
        "Preserve the requirement and ordering, with a direct instruction.",
    ),
    (
        "en",
        "Write a friendly reminder to a teammate to upload the final slides by 3 pm Sydney time on Thursday. Mention the folder name Spring Forum, without implying they are late.",
        "Could you upload the final slides to Spring Forum by 3 pm Sydney time on Thursday? Thanks!",
        "Preserve folder name, deadline and time zone. Avoid blame.",
    ),
    (
        "en",
        "Summarize this incident for the public in two sentences. The 9:05 ferry was cancelled. The 9:35 ferry will take existing tickets. No cause has been confirmed.",
        "The 9:05 ferry was cancelled. Your ticket is valid on the 9:35 ferry.",
        "Both times and ticket validity matter. No invented cause.",
    ),
]
_LANG = ("zh", "en", "ja", "ko")
_TRANSLATIONS = [
    ("安静区", "Quiet zone", "静粛エリア", "정숙 구역"),
    ("发票已发送。", "The invoice has been sent.", "請求書を送信しました。", "청구서를 보냈습니다."),
    (
        "请在周二中午前确认参加人数。",
        "Please confirm the number of attendees by noon on Tuesday.",
        "火曜日の正午までに参加人数をご確認ください。",
        "화요일 정오까지 참석 인원을 확인해 주세요.",
    ),
    (
        "因大雨，露天放映改在 3 号厅举行，开始时间不变。",
        "Due to heavy rain, the outdoor screening has moved to Hall 3. The start time is unchanged.",
        "大雨のため、野外上映の会場を第3ホールに変更しました。開始時刻は変わりません。",
        "폭우로 야외 상영 장소가 3번 홀로 변경되었습니다. 시작 시간은 그대로입니다.",
    ),
]
_PROGRAMMING = [
    (
        "zh",
        "修复 Python 空列表除零错误。将 return sum(xs) / len(xs) 换成一个条件表达式。空列表返回 0，非空才计算。只写完整 return 行，运算符两侧留空格。",
        "return sum(xs) / len(xs) if xs else 0",
        "先判断 xs 是否非空，避免对零除。",
    ),
    (
        "zh",
        "重构 Python 循环。对 names 逐项 strip 后放进列表，用列表推导式，变量必须为 name。只写表达式。",
        "[name.strip() for name in names]",
        "推导式保留输入顺序，不过滤空串。",
    ),
    (
        "zh",
        "函数 valid(n) 应接受 18 岁及以上。现有测试只覆盖 17 和 19。只补一条 Python 断言验证临界年龄，格式 assert valid(整数)。",
        "assert valid(18)",
        "临界值可以发现把 >= 写成 > 的错误。",
    ),
    (
        "zh",
        "修复 SQL 的空值比较。把 WHERE archived_at = NULL 改成标准 SQL 谓词。只写 WHERE 行，关键字大写，不加分号。",
        "WHERE archived_at IS NULL",
        "SQL 中与 NULL 比较应使用 IS NULL。",
    ),
    (
        "en",
        "Replace this Python lookup with dict.get and a fallback of 0. Use a single space after the comma. Return only the expression. counts[key] if key in counts else 0",
        "counts.get(key, 0)",
        "get uses the default for an absent key and preserves stored values.",
    ),
    (
        "en",
        "Fix the off-by-one in for i in range(len(items) + 1):. Keep i and range. Output only the corrected Python loop header.",
        "for i in range(len(items)):",
        "The stop bound is exclusive, so the final index must be len(items)-1.",
    ),
    (
        "en",
        "Write one Python regression assertion for last([]) returning None, using an identity check. No commentary.",
        "assert last([]) is None",
        "An identity check against None directly covers the empty input contract.",
    ),
    (
        "en",
        "A JavaScript test accepted both 0 and false. Replace result == 0 with an expression checking strict equality. Single spaces, no semicolon.",
        "result === 0",
        "Strict equality excludes boolean coercion.",
    ),
]


def _authored():
    for lang, q, key, note in _WRITING:
        yield _item("writing", lang, q, key, note, "local_judge", difficulty="medium")
    for n, versions in enumerate(_TRANSLATIONS):
        for source, target in itertools.permutations(range(4), 2):
            target_lang = _LANG[target]
            instruction = (
                "翻译成自然的简体中文，只返回译文。",
                "Translate into natural English. Only the translation.",
                "自然な日本語に翻訳し、訳文だけを返してください。",
                "자연스러운 한국어로 번역하고 번역문만 답하세요.",
            )[target]
            criteria = (
                "保留原意、时间、数字和语气，接受自然的同义表达。",
                "Preserve meaning, times, numbers and tone. Equivalent wording is welcome.",
                "意味、時刻、数字、丁寧さを保つ。自然な言い換えも可。",
                "의미, 시간, 숫자, 말투를 유지합니다. 자연스러운 다른 표현도 가능합니다.",
            )[target]
            yield _item(
                "translation",
                target_lang,
                instruction + "\n" + versions[source],
                versions[target],
                criteria,
                "local_judge",
                difficulty="easy" if n < 2 else "medium",
            )
    for lang, q, key, note in _PROGRAMMING:
        yield _item("programming", lang, q, key, note, difficulty="easy")
    for family, lang, q, key, note in (
        (
            "office",
            "zh",
            "北京 15:30 开始的视频会议持续 45 分钟。当天东京比北京快 1 小时。东京当地几点结束？仅写 HH:MM。",
            "17:15",
            "东京开始时间是 16:30，再加 45 分钟。",
        ),
        (
            "office",
            "en",
            "A room fits 16. We booked 12 seats plus three speakers and two interpreters. How many people need overflow seats? Digits only.",
            "1",
            "17 attendees minus 16 seats leaves one.",
        ),
        (
            "office",
            "zh",
            "项目有三个里程碑。立项已完成，原型验收待王然确认，试运营由陈琪负责。只写谁应确认原型。",
            "王然",
            "原型验收与试运营的责任人不同。",
        ),
        (
            "office",
            "en",
            "Reply with the calendar date of the next check-in. It runs every 14 days and last met on 2024-02-20. Use YYYY-MM-DD.",
            "2024-03-05",
            "February 2024 had 29 days.",
        ),
        (
            "documents",
            "zh",
            "合同正文写交付期为 30 天。双方签署的补充条款改为 21 天，明确与正文冲突时以补充条款为准。应按多少天排期？只写数字。",
            "21",
            "补充条款优先，正文旧值不再适用。",
        ),
        (
            "documents",
            "en",
            "A policy reimburses train tickets in full and meals up to $25. Taxis require preapproval. A claim lists $48 train, $32 meal and $20 unapproved taxi. Reimbursable dollars, digits only?",
            "73",
            "The train and meal cap contribute 48 + 25. The unapproved taxi contributes zero.",
        ),
        (
            "documents",
            "zh",
            "说明书写明常温保存，开封后需冷藏且三天内用完。周五才开封的样品在周四如何保存？只答常温或冷藏。",
            "常温",
            "开封后的冷藏要求在周四尚未生效。",
        ),
        (
            "documents",
            "en",
            "Minutes list a proposed launch of 12 May. The vote postponed launch until testing ends without setting a date. Give the approved date, or UNKNOWN.",
            "UNKNOWN",
            "A proposal without approval is not a committed date.",
        ),
        (
            "knowledge",
            "zh",
            "个人笔记 A：沿河线周末停运。B：图书馆周日开放。C：机场线每天经停图书馆。周日乘车去图书馆，哪两条笔记直接支持机场线方案？按字母顺序用英文逗号连接。",
            "B,C",
            "B 证明目的地开放，C 证明线路可达。",
        ),
        (
            "knowledge",
            "en",
            "Journal: Jan 3, put the spare key in the desk. Jan 6, moved it to the blue tin. Jan 9, put receipts in the desk. Latest location of the spare key? Reply with two words.",
            "blue tin",
            "Only the Jan 6 entry changes the location of the key.",
        ),
        (
            "knowledge",
            "zh",
            "收据笔记说编号 K8 对应打印机，保修表说 K8 到期日是 2028-08-31，K9 是 2028-09-30。打印机到期日？仅写 YYYY-MM-DD。",
            "2028-08-31",
            "先从打印机找到编号 K8，再查保修日期。",
        ),
        (
            "knowledge",
            "en",
            "Field notes: scope F2 uses adapter S. Adapter S fits case 7, while adapter L fits case 4. Which case holds the adapter needed by F2? Digits only.",
            "7",
            "The notes link F2 to S and S to case 7.",
        ),
        (
            "data",
            "zh",
            "各门店成交数与访客数分别为 18/60、12/40、10/100。合并后的转化率是多少？只写百分比，带 %。",
            "20%",
            "合计 40 单，200 位访客，不能直接平均门店转化率。",
        ),
        (
            "data",
            "en",
            "A weekly series reads 17, 18, 19, 20, 130. Return the median as digits.",
            "19",
            "The middle of the sorted five observations is 19.",
        ),
        (
            "data",
            "zh",
            "某日退货标签为 A、B、A、C、B、A。只统计标签不同的退货种类，有多少种？只写数字。",
            "3",
            "去重后剩 A、B、C。",
        ),
        (
            "data",
            "en",
            "Revenue grew from 240 to 300. Give relative growth as a whole percentage including %.",
            "25%",
            "Growth is (300−240)/240, not a fraction of the new revenue.",
        ),
    ):
        yield _item(family, lang, q, key, note, difficulty="medium")
    for lang, facts, q, key, note in (
        (
            "zh",
            ["这次行程的返程火车是 G23。", "改签为 G87，出发时间不变。", "去程飞机改为 Q19。"],
            "只写当前返程火车的车次。",
            "G87",
            "去程的变化不影响改签后的返程车次。",
        ),
        (
            "zh",
            ["给小周的包裹寄去北门。", "临时改送东门。", "撤销刚才的修改。"],
            "只写最后的送达地点。",
            "北门",
            "撤销临时修改后恢复最初地点。",
        ),
        (
            "en",
            ["The workshop is in Atlas.", "Change the room to Pearl.", "The lunch is in Grove."],
            "Which room holds the workshop now? Room name only.",
            "Pearl",
            "The lunch uses a different room.",
        ),
        (
            "en",
            ["Use project code Q91.", "Replace it with P14.", "Record A20 for the archive."],
            "What was the original project code? Code only.",
            "Q91",
            "The question concerns the initial value, not the latest one.",
        ),
    ):
        ack = "请简要确认。" if lang == "zh" else " Acknowledge briefly."
        yield _item(
            "memory",
            lang,
            facts[0] + ack,
            key,
            note,
            difficulty="hard",
            followups=[facts[1] + ack, facts[2] + ack, q],
        )


def _dynamic(r, n):
    # These values are generated on demand and are not represented as independently authored questions.
    sku = f"A{r.randint(1000, 9999)}"
    available = r.randint(70, 125)
    change = r.randint(2, 25)
    reserve = r.randint(15, 39)
    zh = n % 2 == 0
    instruction = (
        f"读取 {sku} 库存，移走全部可用数量但留下 {reserve} 件。若出现版本冲突，必须重新读取、重新计算、再提交。"
        "用回执工具核对结果，每轮一次调用，最后只写实际移走的数量。"
        if zh
        else f"Read stock for {sku}. Move all but {reserve} units. On a revision conflict read again, recalculate and retry. "
        "Verify with the receipt tool. One call per turn. Finish with only the number moved."
    )
    scenario = dict(sku=sku, available=available, reserve=reserve, change=change, version=r.randrange(1, 99))
    yield _item(
        "agent",
        "zh" if zh else "en",
        instruction,
        available - reserve - change,
        f"{available} − {change} − {reserve} = {available - change - reserve}.",
        "workspace",
        workspace=scenario,
        difficulty="hard",
    ) | dict(source_type="generated")
    suite = ("chart", "ocr", "vision")[n % 3]
    case = tasks.build(suite, seed=r.getrandbits(63), language="zh" if zh else "en", limit=6)[n % 6]
    yield _item(
        "multimodal",
        case["language"],
        case["prompt"],
        case["expected"],
        (
            "对照图中标注，按题目要求的位置和顺序核对。参考值为 "
            if zh
            else "Check the indicated positions in the labelled image. Reference value "
        )
        + str(case["expected"]),
        case["rubric"],
        difficulty=case["difficulty"],
        _image=case["images"][0],
    ) | dict(source_type="generated")


def _held_out(r, count):
    """Private pairs vary both facts and correct answers. No deterministic seed is published."""
    for i in range(count // 2):
        x, y, z = r.sample(range(13, 180), 3)
        change = r.randint(3, 11)
        code = f"R{r.getrandbits(36):09X}"
        lang = "zh" if i % 2 == 0 else "en"
        for j in (0, 1):
            value = x + change * j
            if i % 4 == 0:
                q = f"订单 {code} 的 {value} 箱中每箱 {y} 件。撤回 {z} 件后剩几件？只写整数。"
                ans = value * y - z
                note = f"{value} × {y} − {z} = {ans}"
            elif i % 4 == 1:
                q = f"Run {code} lasted {value} minutes on Monday and {y} on Tuesday. It was idle for {z % x} minutes total. Active minutes, integer only."
                ans = value + y - z % x
                note = f"{value} + {y} − {z % x} = {ans}"
            elif i % 4 == 2:
                q = f"工单 {code} 的初始配额为 {y}，新配额为 {value}，已使用 {min(x, y) - 1}。按新配额还剩几次？只写整数。"
                ans = value - min(x, y) + 1
                note = f"{value} − {min(x, y) - 1} = {ans}"
            else:
                q = f"Shelf {code} has {y} groups of {value} books each. Add {z} loose books. Total books, integer only."
                ans = value * y + z
                note = f"{value} × {y} + {z} = {ans}"
            yield dict(
                id=f"h-{r.getrandbits(64):016x}",
                prompt=q,
                expected=ans,
                explanation=note,
                language=lang,
                family=f"change-{i:03}",
                source_type="generated",
                rubric="number",
                difficulty="medium",
            )


def pack(args):
    selected = set(args.category or CATEGORIES)
    if args.limit is not None and not 1 <= args.limit <= 256:
        raise ValueError("Choose 1–256 questions")
    if args.kind == "concealed":
        if args.seed is not None or args.category or args.limit and args.limit % 2:
            raise ValueError("Use an even size without seed or category for a concealed pack")
        rng = secrets.SystemRandom()
        rows = list(_held_out(rng, args.limit or 32))
        rng.shuffle(rows)
    else:
        rng = random.Random(args.seed if args.seed is not None else 42)
        rows = [v for v in _authored() if v["family"] in selected]
        if args.kind == "daily":
            for n in range(6):
                rows.extend(v for v in _dynamic(rng, n) if v["family"] in selected)
        if not rows:
            raise ValueError("No cases for this category and pack")
        # Round-robin by family so a short sample covers several domains.
        groups = {key: [v for v in rows if v["family"] == key] for key in CATEGORIES}
        rows = [v for batch in itertools.zip_longest(*groups.values()) for v in batch if v][: args.limit]
    with new_folder(args.out) as root:
        dataset = root / "dataset.jsonl"
        for i, row in enumerate(rows):
            row.setdefault("id", f"{row['family']}-{i + 1:03}")
            image = row.pop("_image", None)
            if image:
                row["image"] = f"figure-{i + 1}.png"
                write(root / row["image"], base64.b64decode(image.split(",")[1], validate=True))
        if args.kind == "concealed":
            write(root / "key.jsonl", _lines(rows))
            public = [
                dict(id=v["id"], prompt=v["prompt"], language=v["language"], rubric="unscored") for v in rows
            ]
        else:
            public = rows
        write(dataset, _lines(public))
        tasks.Dataset(dataset)
        if args.kind == "concealed":
            tasks.Dataset(root / "key.jsonl")
        return dict(
            dataset=str(dataset),
            count=len(public),
            kind=args.kind,
            sha256=digest(dataset.read_bytes()),
            categories=sorted({v["family"] for v in rows}) if args.kind != "concealed" else [],
            authored=sum(v["source_type"] == "authored" for v in rows),
            independent_review=False,
        )
