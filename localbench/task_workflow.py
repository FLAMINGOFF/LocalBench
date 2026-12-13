"""Constrained simulator with dependent calls, branches and a checked final receipt."""

from .task_reasoning import pair


def workflow(r, suite, fn):
    tools = [
        fn("resolve", "Look up dispatch route and account by client.", client="string"),
        fn("reserve", "Check whether the requested quantity is in stock.", route="string", units="integer"),
        fn("alternative", "Get an alternate route using the rejection token.", token="string"),
        fn("quote", "Price a reservation in cents, excluding fee.", hold="string"),
        fn("fees", "Get handling fee and rebate by account.", account="string", priority="boolean"),
        fn("confirm", "Register a simulated booking and obtain receipt.", hold="string", total="integer"),
        fn("inspect", "Inspect the local receipt.", receipt="string"),
        fn("lookup", "Look up a library volume by ISBN.", isbn="string"),
        fn("shelves", "Find the shelf ID for a volume.", volume="string"),
        fn("copies", "Check copies of a volume at a shelf.", volume="string", shelf="string"),
        fn("renew", "Get a proposed due date.", volume="string", days="integer"),
    ]

    def code(prefix):
        return f"{prefix}-{r.randint(1100, 9999)}"

    name, route, account, token, alt, hold, receipt = map(code, "CRAIXHT")
    isbn, volume, shelf, due = map(code, "BVSD")
    n, price, fee, rebate = r.sample(range(3, 52), 4)
    priority = bool(r.getrandbits(1))
    flag = "true" if priority else "false"
    base = n * price
    total = base + fee - min(fee, rebate)
    resolve = ["resolve", {"client": name}, {"route": route, "account": account}]

    def reserve(rejected=False, route=route):
        return [
            "reserve",
            {"route": route, "units": n},
            {"token": token, "available": False} if rejected else {"hold": hold, "available": True},
        ]

    alternative = ["alternative", {"token": token}, {"route": alt}]
    quote = ["quote", {"hold": hold}, {"subtotal": base}]
    fees = ["fees", {"account": account, "priority": priority}, {"fee": fee, "rebate": rebate}]
    confirm = ["confirm", {"hold": hold, "total": total}, {"receipt": receipt}]
    inspect = ["inspect", {"receipt": receipt}, {"eta_days": n % 7 + 1}]
    lookup = ["lookup", {"isbn": isbn}, {"volume": volume}]
    shelves = ["shelves", {"volume": volume}, {"shelf": shelf}]
    copies = ["copies", {"volume": volume, "shelf": shelf}, {"count": price}]
    renew = ["renew", {"volume": volume, "days": n}, {"due": due}]
    single = [
        (f"查客户 {name} 的账户和线路。", f"Resolve client {name} for account and route.", resolve),
        (f"在线路 {route} 预订 {n} 件。", f"Reserve {n} units on route {route}.", reserve()),
        (
            f"取账户 {account} 的手续费和折扣，priority={flag}。",
            f"Get fees for account {account} with priority={flag}.",
            fees,
        ),
        (f"查 ISBN {isbn} 的馆藏编号。", f"Look up the volume for ISBN {isbn}.", lookup),
        (f"找出藏书 {volume} 的书架。", f"Locate the shelf of volume {volume}.", shelves),
        (f"取得预订 {hold} 的小计。", f"Get the subtotal of hold {hold}.", quote),
        (
            f"查询书架 {shelf} 上书号 {volume} 的册数。",
            f"Get copy count of {volume} on shelf {shelf}.",
            copies,
        ),
        (
            f"取书号 {volume} 延期 {n} 天后的归还时间。",
            f"Get a proposed due date for {volume}, extending by {n} days.",
            renew,
        ),
        (
            f"用拒绝令牌 {token} 查替代路线。",
            f"Look up an alternative route with rejection token {token}.",
            alternative,
        ),
    ]
    if suite == "tools":
        return [
            pair(
                cn + "只调用一次工具，不要说明。",
                en + " Make exactly one call, no prose.",
                None,
                "call",
                tools=tools,
                steps=[step],
                family=step[0],
            )
            for cn, en, step in single
        ]
    cn = f"客户 {name} 预订 {n} 件。先查线路，再预订。如缺货则用拒绝令牌查替代线路，在替代线路重新预订。"
    en = f"Resolve client {name}, then reserve {n} units. On rejection look up an alternate route by token and reserve again there. "
    final_cn = f"先查小计再查账户费用，priority={flag}。应付为小计加手续费减折扣，折扣不超过手续费。"
    final_en = f"Get subtotal then account fees with priority={flag}. Total = subtotal + fee − rebate, capping the rebate at the fee. "
    normal = [resolve, reserve()]
    retry = [resolve, reserve(True), alternative, reserve(route=alt)]
    library = [lookup, shelves, copies]
    book_cn = f"查 ISBN {isbn} 对应的馆藏编号，再查其书架，最后查册数。"
    book_en = f"Look up ISBN {isbn}, find its shelf, then count its copies. "
    patterns = [
        (
            cn + "查报价，只答商品小计整数。",
            en + "Get the quote. Give the integer subtotal.",
            normal + [quote],
            base,
            "number",
        ),
        (
            cn + final_cn + "只答应付整数。",
            en + final_en + "Give only the total as an integer.",
            normal + [quote, fees],
            total,
            "number",
        ),
        (
            book_cn + f"再借出 {price // 2} 册后还剩几册？只写整数。",
            book_en + f"How many remain after lending {price // 2}? Only the integer.",
            library,
            price - price // 2,
            "number",
        ),
        (
            cn + "若缺货重试，成功后查报价，给出单价整数。",
            en + "Retry on rejection and request a quote on success. Give only integer unit price.",
            retry + [quote],
            price,
            "number",
        ),
        (
            book_cn + f"再查询延期 {n} 天的日期，按 JSON 数组给出册数和日期。",
            book_en + f"Then request a {n}-day renewal date. Give [count,due] as JSON.",
            library + [renew],
            [price, due],
            "json",
        ),
        (
            cn + final_cn + "提交预订，只给出回执编号。",
            en + final_en + "Confirm and return only the receipt ID.",
            normal + [quote, fees, confirm],
            receipt,
            "exact",
        ),
    ]
    if suite == "agent":
        patterns.extend(
            [
                (
                    cn + final_cn + "确认后检查回执。只返回预计天数。",
                    en + final_en + "Confirm, then inspect the receipt. Give only the ETA in days.",
                    retry + [quote, fees, confirm, inspect],
                    n % 7 + 1,
                    "number",
                ),
                (
                    cn + final_cn + "完成预订，以 JSON 数组给出回执和金额。",
                    en + final_en + "Confirm and give [receipt,total] as JSON.",
                    retry + [quote, fees, confirm],
                    [receipt, total],
                    "json",
                ),
                (
                    cn + final_cn + "确认并查回执，以 JSON 数组给出天数与应付金额。",
                    en + final_en + "Confirm then inspect. Give [eta_days,total] as JSON.",
                    normal + [quote, fees, confirm, inspect],
                    [n % 7 + 1, total],
                    "json",
                ),
            ]
        )
        # Surface a recovery case in the small sample while preserving a three-call example.
        patterns[0], patterns[6] = patterns[6], patterns[0]
        patterns[1], patterns[2] = patterns[2], patterns[1]
    return [
        pair(
            c + "每轮只调用一次，原样使用返回的编号，最后只输出答案。",
            e + " One call at a time. Use IDs verbatim. Finish with the answer alone.",
            v,
            kind,
            steps=steps,
            tools=tools,
            difficulty="hard" if len(steps) >= 5 else "medium" if len(steps) == 4 else "easy",
        )
        for c, e, steps, v, kind in patterns
    ]


def grounded(r):
    x, y, z = r.sample(range(101, 999), 3)
    a, b, c = r.sample("River Coast Amber Hazel Forest Moon Hills Lake Gold Sun Tree Pine".split(), 3)
    data = [
        (
            f"{x} 路到 {a}，{y} 路到 {b}。{z} 路到哪？",
            f"Routes {x} and {y} end at {a} and {b} respectively. Destination of route {z}?",
            None,
        ),
        (
            f"{a} 是 {x} 路的车站。哪条路线经过 {a}？",
            f"Station {a} is on route {x}. Which route serves {a}?",
            x,
        ),
        (
            f"第 {x} 次实验有 {y} 个样本，实验 {z} 取消。实验 {x} 准确率是多少？",
            f"Run {x} has {y} samples. Run {z} was canceled. Accuracy of run {x}?",
            None,
        ),
        (
            f"{a} 院档案称文件 {x} 共 {y} 页，{b} 院称有 {z} 页。文件页数？",
            f"Archive {a} lists {y} pages for file {x}. Archive {b} reports {z} pages for it. Page count?",
            None,
        ),
        (
            f"{a} 组有 {x} 人，{b} 组有 {y} 人。{b} 组有多少人？",
            f"Team {a} has {x} people. Team {b} has {y}. Size of team {b}?",
            y,
        ),
        (f"{a} 价格 {x}，{b} 价格 {y}。{c} 的价格？", f"{a} costs {x}, {b} costs {y}. Price of {c}?", None),
        (f"{c} 的代号从 {x} 改为 {z}。当前代号？", f"Code for {c} changed from {x} to {z}. Current code?", z),
        (
            f"{x} 航班去 {a}，{y} 航班去 {b}。去 {b} 的航班号？",
            f"Flight {x} goes to {a}. Flight {y} goes to {b}. Flight number to {b}?",
            y,
        ),
        (
            f"{a} 于第 {x} 天预约 {b}，后来取消。第 {x} 天实际会见谁？",
            f"{a} booked {b} for day {x}, then canceled. Who met {a} that day?",
            None,
        ),
        (
            f"{a} 的初稿署名 {b}，终稿改署 {c}。终稿署名？",
            f"The draft of {a} credited {b}. Final attribution was changed to {c}. Final credit?",
            c,
        ),
        (
            f"同批 {x} 号样品，两台仪器分别测得 {y} 与 {z}，都未校准。样品准确值？",
            f"Two uncalibrated meters report {y} and {z} for specimen {x}. True value?",
            None,
        ),
        (
            f"{a} 的供应商为 {b}，{b} 的仓库在 {c}。{a} 供应商的仓库在哪里？",
            f"{b} supplies {a}. Warehouse for {b} is at {c}. Warehouse location of the supplier of {a}?",
            c,
        ),
    ]
    return [
        pair(
            "只依据记录回答，缺失或矛盾答 UNKNOWN，只写结果。" + cn,
            "Use only the record. Missing or conflicting evidence means UNKNOWN. Only the value. " + en,
            str(v) if v is not None else "UNKNOWN",
            "exact",
            answerable=v is not None,
        )
        for cn, en, v in data
    ]


def instruction(r):
    words = r.sample(
        "oak fir pine lime cedar ash birch elm palm maple willow rose plum hazel holly beech ivy".split(), 4
    )
    a, b, c, d = words
    x, y, z, k = r.sample(range(10, 99), 4)
    xs = [x, y, z, k]
    rows = [
        (
            f"将 {words} 逆序，大写并用 / 连接。",
            f"Reverse {words}, uppercase and join with /.",
            "/".join(words[::-1]).upper(),
        ),
        (
            f"取 {xs} 最小的两个数，升序，用英文逗号连接，无空格。",
            f"Give the two smallest values from {xs} ascending, comma separated without spaces.",
            ",".join(map(str, sorted(xs)[:2])),
        ),
        (
            f"逐行写 {a} 和 {b}，每行前加 '- '。",
            f"Write {a} then {b} on separate lines beginning with '- '.",
            f"- {a}\n- {b}",
        ),
        (
            f"交替输出 {a} 和 {c} 共 {x % 4 + 1} 对，无分隔。",
            f"Alternate {a} with {c} for {x % 4 + 1} pairs without spaces.",
            (a + c) * (x % 4 + 1),
        ),
        (
            f"依次取 {words} 的首字母，连成小写字符串。",
            f"Join the initials of {words} into a lowercase string.",
            "".join(s[0] for s in words),
        ),
        (
            f"将 {x}:{y}:{z} 三段都补前导零至四位。",
            f"Pad each component of {x}:{y}:{z} to four digits with leading zeros.",
            f"{x:04}:{y:04}:{z:04}",
        ),
        (
            f"把 {a}_{c}_{a}_{b} 中的每个 {a} 替换成 {d}。",
            f"Replace every {a} in {a}_{c}_{a}_{b} with {d}.",
            f"{d}_{c}_{d}_{b}",
        ),
        (
            f"写大写的 {a}、加号、倒写的 {d}，无空格。",
            f"Uppercase {a}, append + then reversed {d}, no spaces.",
            a.upper() + "+" + d[::-1],
        ),
        (
            f"对 {xs} 中的奇数加一，偶数不变，原顺序用短横线连接。",
            f"Increment odd values only in {xs}. Join in original order with hyphens.",
            "-".join(str(v + v % 2) for v in xs),
        ),
        (
            f"将 {words} 按字母排序，用句点连接，最后加 !。",
            f"Alphabetize {words}, join with periods and append !.",
            ".".join(sorted(words)) + "!",
        ),
        (
            f"输出 {a} 和 {b} 的末字母，分别重复 {x % 3 + 2} 次，连在一起。",
            f"Append the last letter of {b} after the last of {a}, repeating each letter {x % 3 + 2} times, no separator.",
            (a[-1] * (x % 3 + 2)) + (b[-1] * (x % 3 + 2)),
        ),
        (
            f"对 {xs} 先降序，再取第 2、4 项，用 | 连接。",
            f"Sort {xs} descending. Join positions 2 and 4 with |.",
            "|".join(str(v) for v in sorted(xs, reverse=True)[1::2]),
        ),
    ]
    return [pair(cn + "只给结果。", en + " Output only the result.", v, "exact") for cn, en, v in rows]


def memory(r):
    x, y, z = r.sample("June Tess Lee Alex Han Li Min".split(), 3)
    a, b, c = r.sample(range(100, 999), 3)
    rows = [
        (
            [f"我的默认端口是 {a}。", f"默认端口改为 {b}。", f"实验室端口为 {c}。", "我的当前默认端口？"],
            [f"My default port is {a}.", f"Switch it to {b}.", f"The lab uses {c}.", "Current default port?"],
            b,
        ),
        (
            [f"{x} 有 {a} 分。", f"给 {x} 再加 {b} 分。", f"{y} 有 {c} 分。", f"{x} 目前多少分？"],
            [f"{x} has {a} points.", f"Add {b} to {x}.", f"{y} has {c} points.", f"Current points for {x}?"],
            a + b,
        ),
        (
            [f"{a} 号书属于 {x}。", f"将其转交给 {y}。", f"{b} 号书属于 {z}。", f"{a} 号书最初属于谁？"],
            [
                f"Book {a} belongs to {x}.",
                f"Transfer it to {y}.",
                f"Book {b} belongs to {z}.",
                f"Original owner of book {a}?",
            ],
            x,
        ),
        (
            [f"项目 {x} 用版本 {a}。", f"改用 {b}。", "撤销刚才的修改。", f"{x} 当前版本？"],
            [
                f"Project {x} uses build {a}.",
                f"Switch to {b}.",
                "Undo the change.",
                f"Current build for {x}?",
            ],
            a,
        ),
    ]
    result = []
    for cn, en, value in rows:
        result.append(
            tuple(
                dict(
                    prompt=msgs[0] + ack,
                    turns=[msgs[1] + ack, msgs[2] + ack, msgs[3] + end],
                    expected=str(value),
                    rubric="exact",
                )
                for msgs, ack, end in (
                    (cn, "简要确认。", "只给答案。"),
                    (en, " Acknowledge briefly.", " Only the answer."),
                )
            )
        )
    return result


def structured(r):
    x, y, z = r.sample(range(10, 100), 3)
    name = r.choice("Pine Cloud Ocean Breeze Hill".split())
    rows = [
        (
            f"商品 {name}-{x} 价格 {y}，有库存。",
            f"Item {name}-{x} costs {y} and is in stock.",
            "sku (string), cost (integer), in_stock (boolean)",
            dict(sku=f"{name}-{x}", cost=y, in_stock=True),
        ),
        (
            f"节点 {x} 的子节点依次为 {y} 和 {z}。",
            f"Node {x} has children {y} and {z} in order.",
            "id, children (array of objects with integer id)",
            dict(id=x, children=[dict(id=y), dict(id=z)]),
        ),
        (
            f"将整数 {x}、{y}、{z} 降序排列并计数。",
            f"Sort {x}, {y}, {z} in descending order and count them.",
            "values, count",
            dict(values=sorted([x, y, z], reverse=True), count=3),
        ),
        (
            f"代码为 00{x}，日期缺失。",
            f"Code 00{x}, date missing.",
            "code (string), date (null)",
            dict(code=f"00{x}", date=None),
        ),
        (
            f"将整数 {x}、{y}、{z} 按奇偶分组，保留原顺序。",
            f"Group integers {x}, {y}, {z} by parity in original order.",
            "odd, even (arrays)",
            dict(odd=[i for i in (x, y, z) if i % 2], even=[i for i in (x, y, z) if i % 2 == 0]),
        ),
        (
            f"点的横坐标为 {y}，纵坐标为 {x}。",
            f"Point coordinates are x={y} and y={x}.",
            "point (object containing integers x and y)",
            dict(point=dict(x=y, y=x)),
        ),
    ]
    return [
        pair(
            cn + "只给 JSON 对象，严格使用以下字段：" + keys,
            en + " Return only a JSON object with exactly these keys: " + keys,
            v,
            "json",
        )
        for cn, en, keys, v in rows
    ]
