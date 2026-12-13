"""Original Chinese/English paired tasks. Parallel versions share the same answer key.

All outputs are language-neutral so matching rules cannot favor one spelling
system. Difficulty reflects the number and kind of operations required.
"""

# English problem, Chinese problem, expected answer as a JSON value or exact string.
_EASY = (
    (
        "The rehearsal moved from Hall 2 to Hall 7. Which hall number is current?",
        "彩排从 2 号厅移到 7 号厅。现在是几号厅？",
        7,
    ),
    (
        "A lift passes floors 2 and 3 before stopping at 4. Count stops, excluding departure.",
        "电梯经过二楼、三楼，停在四楼。不算起点，一共停了几次？",
        1,
    ),
    (
        "Read the code in 'ref [Q-71], batch [T-9]'. Give only the batch code.",
        "记录为“参考号 [Q-71]，批次 [T-9]”。只给出批次代码。",
        "T-9",
    ),
    (
        "A recipe for four needs 320 g of rice. How many grams for one at the same ratio?",
        "四人份食谱用米 320 克。按相同比例，一人份需要几克？",
        80,
    ),
    (
        "Order these from coldest to warmest as an array of values: 3, −8, 0 °C.",
        "将 3、−8、0 摄氏度从冷到热排列，输出数值数组。",
        [-8, 0, 3],
    ),
    (
        "A drawer contains two pairs of gloves and one spare glove. How many individual gloves?",
        "抽屉里有两副手套和一只备用手套。共多少只？",
        5,
    ),
    (
        "The code is the last two letters of PLAN followed by the first digit of 507.",
        "取 PLAN 的最后两个字母，再接上 507 的首位数字，得到什么代码？",
        "AN5",
    ),
    (
        "Choose the unit of area. A. metre B. hectare C. litre. Give one letter.",
        "选择面积单位。A. 米 B. 公顷 C. 升。只写字母。",
        "B",
    ),
    ("How many distinct symbols occur in AABBCBA?", "AABBCBA 中一共有几种不同的符号？", 3),
    (
        "A train leaves at 09:55 and arrives at 10:08 on the same day. How many minutes?",
        "列车当天 09:55 出发，10:08 到达。全程多少分钟？",
        13,
    ),
    (
        "At noon the tank is half full. Its capacity is 46 L. How many litres remain?",
        "中午水箱恰好半满，容量 46 升。里面有几升水？",
        23,
    ),
    ("Which value occurs most often in 5, 9, 5, 4, 1?", "5、9、5、4、1 中出现次数最多的数字是几？", 5),
    ("Convert 2 hours and 15 minutes to minutes.", "把两小时十五分钟换算成分钟。", 135),
    (
        "Which alphabetic label is between J and L in the English alphabet?",
        "英文字母表中位于 J 和 L 之间的字母是什么？",
        "K",
    ),
    (
        "Ticket A costs 12 and includes lunch. B costs 9 with lunch sold separately. Which includes lunch? A or B.",
        "A 票 12 元含午餐，B 票 9 元午餐另购。哪张票含午餐？回答 A 或 B。",
        "A",
    ),
    (
        "A shelf holds 12 books. Return the number of free spaces after placing nine books.",
        "一层书架能放 12 本书，放入 9 本后还有几个空位？",
        3,
    ),
    ("What is the first even number strictly larger than 18?", "严格大于 18 的第一个偶数是几？", 20),
    ("How many times does the pattern AB occur in ABBABAB?", "ABBABAB 中 AB 出现几次？", 3),
)

_MEDIUM = (
    (
        "An event runs 23:45–00:35 across midnight. Ignore clock changes. Give the duration in minutes.",
        "活动从 23:45 持续到次日 00:35，忽略时钟调整。持续多少分钟？",
        50,
    ),
    (
        "A card is valid through 31 May inclusive. On 1 June can it still be used? Give a JSON boolean.",
        "卡片有效至 5 月 31 日（含当日）。6 月 1 日还能用吗？输出 JSON 布尔值。",
        False,
    ),
    (
        "A bag has 5 blue and 4 green stones. How many draws without replacement guarantee two of one color?",
        "袋中有 5 颗蓝石和 4 颗绿石。不放回地摸几颗才能保证至少两颗同色？",
        3,
    ),
    (
        "In a queue C is immediately ahead of A. B is last and D first. Only these four queue. Give the order as a string.",
        "队中只有四人，C 紧挨在 A 前面，B 最后，D 最前。按顺序输出四个字母组成的字符串。",
        "DCAB",
    ),
    (
        "Two discounts of 20% then 10% apply to a price of 150. Give the final amount.",
        "标价 150 元，先打八折再打九折。最终价格是多少？",
        108,
    ),
    (
        "A balance is 63 after a withdrawal of 17 and a deposit of 12, in that order. What was the opening balance?",
        "账户先取出 17 元再存入 12 元，余额 63 元。初始余额是多少？",
        68,
    ),
    (
        "Shift each digit one place right circularly in 47291. Give the resulting integer.",
        "将 47291 的各位循环右移一位。结果是哪个整数？",
        14729,
    ),
    (
        "Report [min,max] excluding the single outlier above 100: 12, 8, 121, 16, 8.",
        "排除唯一超过 100 的异常值后，按 [最小值,最大值] 汇报 12、8、121、16、8。",
        [8, 16],
    ),
    (
        "All K are M. No M are T. Can a K also be T? Give a JSON boolean.",
        "所有 K 都是 M，没有 M 是 T。K 可能同时是 T 吗？输出 JSON 布尔值。",
        False,
    ),
    (
        "Each box fits six lamps. For 37 lamps, how many empty spaces are left in the minimum number of boxes?",
        "每箱可放六盏灯。用最少的箱子装 37 盏灯，最终空出几个位置？",
        5,
    ),
    (
        "Round 17:53 to the nearest quarter-hour. Return the time in HH:MM.",
        "把 17:53 四舍五入到最近的一刻钟，以 HH:MM 格式返回。",
        "18:00",
    ),
    (
        "In a cyclic sequence R,G,B repeated from position 1, what occupies position 101?",
        "R、G、B 从第 1 位开始循环排列。第 101 位是哪个字母？",
        "G",
    ),
    ("If y=3x−4 and y=20, what is 2x+1?", "若 y=3x−4 且 y=20，求 2x+1。", 17),
    (
        "At most two of four guests may attend. How many distinct pairs could attend if exactly two do?",
        "四名受邀者至多来两人。若恰好来两人，有几种不同组合？",
        6,
    ),
    (
        "Three runs took 12, 10 and 17 seconds. What time in seconds would a fourth run need to make the mean 14?",
        "三次用时分别为 12、10、17 秒。若四次平均用时为 14 秒，第四次应为几秒？",
        17,
    ),
    (
        "Archive rows read X:3, Y:8, X:5. Last entry wins. Return the current values as an object keyed X and Y.",
        "记录依次为 X:3、Y:8、X:5。以最后一次为准，返回以 X、Y 为键的对象。",
        {"X": 5, "Y": 8},
    ),
    (
        "An error repeats every 14 days starting on day 3. What is the first occurrence strictly after day 42?",
        "从第 3 天开始每隔 14 天发生一次错误。第 42 天之后首次出现在第几天？",
        45,
    ),
    (
        "How many digits are printed when numbering pages 1 through 25 with no leading zeros?",
        "页码从 1 到 25，不补前导零，共印出几个数字字符？",
        41,
    ),
)

_HARD = (
    (
        "Choose a positive integer below 50 with remainder 2 modulo 7 and remainder 1 modulo 5. Give the largest.",
        "在小于 50 的正整数中，找出除以 7 余 2、除以 5 余 1 的最大值。",
        16,
    ),
    (
        "A clock gains 4 minutes per real hour. Set correctly at 08:00, what is the real time when it first shows 11:12? HH:MM.",
        "一只钟每实际一小时快 4 分钟，08:00 调准。第一次显示 11:12 时实际是几点？用 HH:MM。",
        "11:00",
    ),
    (
        "An 8 by 6 rectangle loses a 2 by 2 square at each corner. Find the remaining perimeter.",
        "一个长 8 宽 6 的矩形从四角各剪去边长 2 的正方形。剩余图形周长是多少？",
        28,
    ),
    (
        "A and B take 6 and 12 hours alone. Both work one hour, then B leaves. How many more minutes does A need?",
        "甲乙单独完成分别需 6 小时和 12 小时。合作一小时后乙离开，甲还需多少分钟？",
        270,
    ),
    (
        "Of 60 readers, 36 read A, 30 read B and 12 read neither. How many read exactly one?",
        "60 名读者中 36 人读 A，30 人读 B，12 人都不读。只读其中一种的有几人？",
        30,
    ),
    (
        "An item sells for 240 after a 25% increase then a 20% discount. What was the original amount?",
        "商品先涨价 25%，再打八折，成交价 240 元。原价是多少？",
        240,
    ),
    (
        "Two trains leave together every 18 and 24 minutes respectively. Starting together at 09:10, when is their third joint departure counting the start? HH:MM.",
        "两班车分别每隔 18 分钟、24 分钟发车。09:10 同时发车，算作第一次，第三次同时发车是几点？用 HH:MM。",
        "11:34",
    ),
    (
        "A 3-digit PIN uses distinct digits 1–5. The first digit is even and the last odd. Count valid PINs.",
        "三位密码从 1 至 5 中选互异数字，首位偶数、末位奇数。共有多少个密码？",
        18,
    ),
    (
        "A square's area grows by 44% after its side grows by a fixed percentage. Give that positive percentage as an integer.",
        "正方形边长按固定百分比增加后，面积增加 44%。边长增加了百分之几？只写整数。",
        20,
    ),
    (
        "The first three entries of a list are 2,3,5. Each later entry sums the previous three. Give entries 5 and 6 as an array.",
        "数列前三项为 2、3、5，之后每项是前三项之和。按顺序用数组给出第 5、6 项。",
        [18, 33],
    ),
    (
        "A three-person panel chosen from four engineers and three designers must have more engineers than designers. Count panels.",
        "从四名工程师与三名设计师中选三人，工程师人数必须更多。共有几种选法？",
        22,
    ),
    ("Expand (2x−3)^4. Give the coefficient of x².", "展开 (2x−3)^4，求 x² 的系数。", 216),
    ("Given 3a+2b=23 and a+b=9, return [a,b].", "已知 3a+2b=23 且 a+b=9，输出 [a,b]。", [5, 4]),
    (
        "A jar starts at 40% juice, volume 500 mL. Remove 100 mL after mixing, then add 100 mL water. Give the new percentage as an integer.",
        "500 毫升饮料中果汁占 40%。混匀后倒出 100 毫升，再加 100 毫升水。新的果汁百分比是多少？只写整数。",
        32,
    ),
    (
        "Count paths from (0,0) to (3,2) using unit right/up steps that avoid (1,1).",
        "从 (0,0) 每次向右或向上走一格到 (3,2)，不经过 (1,1) 的路径有几条？",
        4,
    ),
    (
        "The product of two consecutive positive integers is 342. Give their sum.",
        "两个连续正整数的积为 342。它们的和是多少？",
        37,
    ),
    (
        "In a box 3 red and 5 blue balls are distinct. Count unordered samples of 3 that include at least one of each color.",
        "盒中 3 个红球、5 个蓝球均可区分。无序取 3 球，要求两种颜色都有，取法有几种？",
        45,
    ),
    (
        "A retailer buys 12 units at 14 each and 8 at 19 each. For a 25% profit on cost, what uniform unit price is needed?",
        "商店以每件 14 元买入 12 件，又以每件 19 元买入 8 件。要按总成本盈利 25%，统一单价应为多少？",
        20,
    ),
)


def cases():
    for index, triple in enumerate(zip(_EASY, _MEDIUM, _HARD, strict=True)):
        for level, (en, zh, expected) in zip(("easy", "medium", "hard"), triple, strict=True):
            kind = "exact" if isinstance(expected, str) else "json"
            for language, prompt in (("en", en), ("zh", zh)):
                if language == "en":
                    rule = " Output only the answer." if kind == "exact" else " Output only a JSON value."
                else:
                    rule = "只输出答案。" if kind == "exact" else "只输出一个 JSON 值。"
                yield dict(
                    language=language,
                    difficulty=level,
                    prompt=prompt + rule,
                    expected=expected,
                    rubric=kind,
                    pair=f"{level}-{index + 1:02}",
                    origin="authored",
                )
