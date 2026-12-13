"""Parallel, exact-answer questions. Both languages share operands and answer keys."""

import itertools
import math
import statistics

from .task_banks import code_cases


def pair(cn, en, value, rubric="number", **fields):
    if rubric == "number":
        cn += " 只输出整数。"
        en += " Only an integer."
    return tuple(dict(prompt=q, expected=value, rubric=rubric, **fields) for q in (cn, en))


def choices(r, cn, en, items, correct=0):
    pos = list(range(len(items)))
    r.shuffle(pos)

    def options(i):
        return "\n" + "\n".join(f"{chr(65 + j)}. {items[k][i]}" for j, k in enumerate(pos))

    return pair(
        cn + options(0) + "\n只写选项字母。",
        en + options(1) + "\nOnly the option letter.",
        chr(65 + pos.index(correct)),
        "exact",
    )


def arithmetic(r):
    a, b, c, d = r.sample(range(12, 93), 4)
    x, y, z = r.sample(range(2, 12), 3)
    lo, hi = sorted([a, b])
    p = r.randrange(10, 65, 5)
    return [
        pair(
            f"从 {lo} 到 {hi} 的所有整数之和是多少，含首尾？",
            f"Sum all integers from {lo} through {hi} inclusive.",
            (lo + hi) * (hi - lo + 1) // 2,
        ),
        pair(f"求方程 {a}x − {b} = {a * z - b} 的解。", f"Solve {a}x − {b} = {a * z - b}.", z),
        pair(
            f"将十六进制数 {a:02X}{b:02X} 转成十进制。",
            f"Convert hexadecimal {a:02X}{b:02X} to decimal.",
            256 * a + b,
        ),
        pair(
            f"边长为 {a} 和 {b} 的矩形外侧铺宽 {x} 的小径，小径面积是多少？",
            f"A path of width {x} surrounds a {a} by {b} rectangle. Find the area of the path.",
            (a + 2 * x) * (b + 2 * x) - a * b,
        ),
        pair(
            f"求行列式 |{a} {b}; {c} {d}|。",
            f"Compute the determinant with rows [{a},{b}] and [{c},{d}].",
            a * d - b * c,
        ),
        pair(
            f"原价 {a * 100} 元的票降价 {p}%，买 {x} 张要多少元？",
            f"Tickets cost {a * 100} credits before a {p}% discount. How much for {x}?",
            a * (100 - p) * x,
        ),
        pair(
            f"等差数列首项 {x}，公差 {y}。求前 {a} 项的和。",
            f"An arithmetic series begins at {x} with step {y}. Sum its first {a} terms.",
            a * (2 * x + (a - 1) * y) // 2,
        ),
        pair(
            f"有 {a} 个字母可用，三个字母互不相同的字符串有多少种？",
            f"Form three-letter strings without repetition from {a} available letters. How many?",
            a * (a - 1) * (a - 2),
        ),
        pair(f"若 u+v={a + b} 且 u−v={a - b}，求 uv。", f"If u+v={a + b} and u−v={a - b}, find uv.", a * b),
        pair(
            f"{x} 个数的平均数是 {a}。再加一个数，平均数变成 {b}，加入的是几？",
            f"The mean of {x} numbers is {a}. A new number changes the mean to {b}. Find that number.",
            (x + 1) * b - x * a,
        ),
        pair(
            f"每隔 {a}、{b}、{z} 分钟各有一班车。刚同时发车，多少分钟后首次再次同时发车？",
            f"Three buses leave every {a}, {b} and {z} minutes. They just departed together. Minutes until the next joint departure?",
            math.lcm(a, b, z),
        ),
        pair(
            f"分别有 {a} 个红球和 {b} 个蓝球，每个球不同。选两个同色球，不计顺序，有几种选法？",
            f"From {a} red and {b} blue distinct marbles, how many unordered pairs have matching colors?",
            math.comb(a, 2) + math.comb(b, 2),
        ),
        pair(f"求 {a}^{b} 除以 {c} 的余数。", f"Compute the remainder of {a}^{b} modulo {c}.", pow(a, b, c)),
        pair(
            f"求 ({x}+{y}t)^4 展开式中 t² 的系数。",
            f"Find the coefficient of t² in ({x}+{y}t)^4.",
            6 * x * x * y * y,
        ),
        pair(
            f"满足 u+v+w={a} 的非负整数有序三元组有多少个？",
            f"Count ordered triples of nonnegative integers satisfying u+v+w={a}.",
            math.comb(a + 2, 2),
        ),
        pair(
            f"从 1 到 {a * b}，能被 {x} 或 {y} 整除的整数有几个？",
            f"From 1 through {a * b}, how many integers are divisible by {x} or {y}?",
            a * b // x + a * b // y - a * b // math.lcm(x, y),
        ),
        pair(
            f"在 {a} 个位置选 3 个，所选位置两两不相邻。有多少种选法？",
            f"Choose three positions out of {a} in a row with no adjacent choices. How many selections?",
            math.comb(a - 2, 3),
        ),
        pair(
            f"网格中从 (0,0) 到 ({x},{y})，每次只能向右或向上走一格，避开 (1,1) 的路径有几条？",
            f"Unit moves only right or up from (0,0) to ({x},{y}). Count paths avoiding (1,1).",
            math.comb(x + y, x) - 2 * math.comb(x + y - 2, x - 1),
        ),
    ]


def logical(r):
    names = r.sample(
        ["Ada", "Leo", "Mina", "Kai", "Luz", "Ivy", "May", "Zen", "Ali", "Rin", "Joe", "Tom", "Sam", "Eli"], 5
    )
    a, b, c, d, e = names
    m, n, k = r.sample(range(11, 95), 3)
    place = r.randint(1, 5)

    def exact(cn, en, answer):
        return pair(cn + " 只写答案。", en + " Only the answer.", str(answer), "exact")

    # A stable topological order gives a unique answer without relying on world knowledge.
    return [
        exact(
            f"{a} 后面紧跟 {b}，{b} 后面紧跟 {c}，{d} 比 {c} 晚，{e} 最后。五人中第 {place} 位是谁？",
            f"{b} came immediately after {a}, followed immediately by {c}. {d} followed {c} and {e} was last. Of these five who finished in position {place}?",
            names[place - 1],
        ),
        exact(
            f"{a}、{b}、{c} 各负重 {m}、{n}、{k} 千克。谁的负重居中？",
            f"{a}, {b}, {c} carry {m}, {n}, {k} kg respectively. Who carries the median load?",
            sorted(zip((m, n, k), (a, b, c)))[1][1],
        ),
        exact(
            f"{a}、{b} 至少一人到场。{b} 只有在 {c} 在场时才来，{c} 缺席。谁必在场？",
            f"At least one of {a} or {b} attends. {b} only attends with {c}. {c} is absent. Who must attend?",
            a,
        ),
        exact(
            f"将队列 {names} 的队首移到队尾，重复 {m} 次，谁排第一？",
            f"Starting with {names}, move the front person to the back {m} times. Who leads?",
            names[m % 5],
        ),
        exact(
            f"无向图的边为 {a}-{b}、{b}-{c}、{b}-{d}、{e}-{c}。哪个顶点有三个邻居？",
            f"Undirected links are {a}-{b}, {b}-{c}, {b}-{d}, {e}-{c}. Which vertex has three neighbors?",
            b,
        ),
        exact(
            f"{a} 放了 {m} 张卡，{b} 在上面放了 {n} 张，{c} 从顶部取掉 {n} 张。最上面是谁的卡？",
            f"{a} piles up {m} cards. {b} adds {n} cards on top and {c} removes the top {n}. Whose card is now on top?",
            a,
        ),
        exact(
            f"有向环 {a}→{b}→{c}→{d}→{a}。从 {b} 走 {m} 步到哪里？",
            f"A cycle goes {a}→{b}→{c}→{d}→{a}. Where do {m} steps from {b} end?",
            names[(m + 1) % 4],
        ),
        exact(
            f"从第 {n} 分钟起，钟每隔 {m} 分钟响一次。严格晚于第 {n + k} 分钟的第一次鸣响在第几分钟？",
            f"Chimes every {m} minutes starting at minute {n}. First chime strictly after minute {n + k}?",
            n + (k // m + 1) * m,
        ),
        exact(
            f"{a}、{b}、{c} 各持不同的红、绿、蓝卡之一。{b} 持绿卡，{c} 没有蓝卡。谁持蓝卡？",
            f"{a}, {b}, {c} hold distinct red, green and blue cards. {b} holds green. {c} does not hold blue. Who holds blue?",
            a,
        ),
        exact(
            f"24 小时制 {m % 24:02}:{n % 60:02} 之后 {k} 分钟的小时数是多少？保留两位。",
            f"It is {m % 24:02}:{n % 60:02}. Give the two-digit hour {k} minutes later.",
            f"{(m % 24 + (n % 60 + k) // 60) % 24:02}",
        ),
        exact(
            f"{a}、{b} 恰一人持票，{b}、{c} 也恰一人持票，{c} 持票。谁无票？",
            f"Exactly one each of ({a},{b}) and ({b},{c}) has a ticket. {c} has one. Who lacks one?",
            b,
        ),
        exact(
            f"{a}、{b}、{c} 三人中一人说谎。{a} 说 {b} 在说谎，{b} 说 {a} 在说谎，{c} 说 {a} 说真话。谁说谎？",
            f"Of {a}, {b} and {c}, one lies. {a} says {b} lies, {b} says {a} lies, {c} says {a} is truthful. Who lies?",
            b,
        ),
        exact(
            f"五人按 {names} 围成环。从 {a} 出发，顺时针前进 {m} 位，再逆时针退 {n} 位，最后顺时针 {k} 位。落在哪位？",
            f"Clockwise circle {names}. From {a} move {m} clockwise, {n} back, then {k} clockwise. Who is there?",
            names[(m - n + k) % 5],
        ),
        exact(
            f"{a} 和 {b} 工期分别是 {m}、{n} 天，可同时开工。{c} 要 {k} 天，必须在两者都结束后开工。最短总工期是多少天？",
            f"Jobs {a} and {b} take {m} and {n} days in parallel. Job {c} needs {k} days after both finish. Minimum duration in days?",
            max(m, n) + k,
        ),
        exact(
            f"从第 {m} 页开始编号，每本 {n} 页，连续编号，第 {k} 本的最后一页编号是多少？",
            f"Number pages continuously from {m} across books of {n} pages. Last page number of book {k}?",
            m + n * k - 1,
        ),
        exact(
            f"按 {names} 排列。先交换第 2 和 4 人，再将整行颠倒，最后将首人移到末尾。第 {place} 位是谁？",
            f"Line up as {names}. Swap positions 2 and 4, reverse the line, then move the leader to the end. Who is in position {place}?",
            [b, c, d, a, e][place - 1],
        ),
        exact(
            f"{a} 先于 {b}，{c} 在 {b} 和 {d} 之间且晚于 {b}。{e} 比 {a} 早。五人中第 {place} 名是谁？",
            f"{a} precedes {b}, {c} is between {b} and {d} and after {b}. {e} precedes {a}. Who ranks {place} out of five?",
            [e, a, b, c, d][place - 1],
        ),
        exact(
            f"底部到顶部堆叠 {names}。将顶部两块按取下顺序放入队列，再将队首放回顶部。此时顶部是谁？",
            f"Stack {names} bottom to top. Queue the top two in removal order. Push the front of that queue back onto the stack. Name the top.",
            e,
        ),
    ]


def tracing(r):
    result = []
    for task in code_cases(r):
        sql = "SQL, one number" in task["prompt"]
        cn = (
            task["prompt"]
            .replace("Predict the output as one JSON value.", "以一个 JSON 值写出输出结果。")
            .replace("SQL, one number", "SQL，单个数值")
            .replace("C integer arithmetic", "C 整数运算")
        )
        if sql:
            cn = cn.replace("Table T column x has ", "表 T 的 x 列为 ").replace(" and NULL", " 和 NULL")
        result.append((dict(task, prompt=cn), task))
    return result


def coding(r):
    k = r.randint(3, 53)
    inputs = [
        [],
        [k],
        [k, -k],
        [0, 0, 0],
        [k - 1, k, k + 1],
        [-1, 2, -3, 4],
        [k, k, 0, k],
        [-k - 1, -1, 0, k + 1],
    ]
    inputs.extend([[r.randint(-2 * k, 2 * k) for _ in range(n)] for n in (1, 3, 5, 12, 29, 47)])
    specs = [
        (
            "shift",
            f"每个元素加 {k}，返回列表",
            f"return the list with {k} added to each element",
            lambda xs: [v + k for v in xs],
        ),
        (
            "above",
            f"返回严格大于 {k} 的元素个数",
            f"count elements strictly greater than {k}",
            lambda xs: sum(x > k for x in xs),
        ),
        (
            "clip",
            f"将每个元素限制在闭区间 [−{k},{k}] 内，返回列表",
            f"clamp each value to [−{k},{k}] and return the list",
            lambda xs: [min(k, max(-k, v)) for v in xs],
        ),
        (
            "weighted",
            f"返回各元素与其序号乘积之和，序号从 {k} 开始",
            f"sum each element times its index with indices starting at {k}",
            lambda xs: sum(i * v for i, v in enumerate(xs, k)),
        ),
        (
            "stride",
            f"返回下标为 {k} 的倍数的元素列表，下标从 0 起",
            f"return items at zero-based indices divisible by {k} as a list",
            lambda xs: xs[::k],
        ),
        (
            "bounds",
            f"返回在 [0,{k}] 内的所有值之和",
            f"sum the values within [0,{k}] inclusive",
            lambda xs: sum(v for v in xs if 0 <= v <= k),
        ),
        (
            "balance",
            f"从 {k} 开始依次加上各元素，返回每次加完的值组成的列表",
            f"start at {k} and return a list of running totals after each addition",
            lambda xs: list(itertools.accumulate(xs, initial=k))[1:],
        ),
        (
            "rotate",
            f"将列表循环左移 {k} 次，空列表返回 []",
            f"rotate left {k} times and return the resulting list, [] if empty",
            lambda xs: xs[k % len(xs) :] + xs[: k % len(xs)] if xs else [],
        ),
        (
            "ordered",
            f"去重后按与 {k} 的距离从近到远排序，等距时小值优先，返回列表",
            f"deduplicate and sort by absolute distance from {k}, smaller first on ties, returning a list",
            lambda xs: sorted(set(xs), key=lambda v: (abs(v - k), v)),
        ),
        (
            "tails",
            f"返回最后 {k} 个位置中偶数的平方和，不足时考虑全部位置",
            f"sum the squares of the even values in the last {k} positions, or all positions if shorter",
            lambda xs: sum(v * v for v in xs[-k:] if v % 2 == 0),
        ),
        (
            "jumps",
            f"相邻差的绝对值至少为 {k} 时，收集后一项下标，返回从 0 开始的下标列表",
            f"return zero-based indices i>0 with abs(xs[i]-xs[i-1]) at least {k}",
            lambda xs: [i for i in range(1, len(xs)) if abs(xs[i] - xs[i - 1]) >= k],
        ),
        (
            "median",
            f"在列表中额外加入一次 {k}，返回较小中位数，元素奇数时返回中位数",
            f"include one extra value {k} then return the lower median (the middle value for odd length)",
            lambda xs: statistics.median_low([*xs, k]),
        ),
        (
            "pair_count",
            f"统计满足 i<j 且 xs[i]+xs[j]={k} 的下标对数",
            f"count pairs of indices i<j with xs[i]+xs[j]={k}",
            lambda xs: sum(a + b == k for a, b in itertools.combinations(xs, 2)),
        ),
        (
            "runs",
            f"返回连续大于等于 {k} 的最长区段长度，不存在返回 0",
            f"return the longest run length of values at least {k}, or 0",
            lambda xs: max(
                (len(list(g)) for b, g in itertools.groupby(xs, lambda v: v >= k) if b), default=0
            ),
        ),
        (
            "windows",
            f"返回长度为 {k} 的所有连续窗口的和，按起点顺序组成列表",
            f"return the sums of all consecutive windows of length {k}, as a list in start order",
            lambda xs: [sum(xs[i : i + k]) for i in range(len(xs) - k + 1)],
        ),
        (
            "blocks",
            f"将列表分成容量为 {k} 的连续块，末块允许不足。返回每块的最大值组成的列表",
            f"split into consecutive chunks of size {k}, including a short last chunk, and return the maxima as a list",
            lambda xs: [max(xs[i : i + k]) for i in range(0, len(xs), k)],
        ),
        (
            "mod_sum",
            f"返回所有非空连续子数组中，元素和能被 {k} 整除的个数",
            f"count nonempty contiguous subarrays whose sums are divisible by {k}",
            lambda xs: sum(sum(xs[i:j]) % k == 0 for i in range(len(xs)) for j in range(i + 1, len(xs) + 1)),
        ),
        (
            "unique",
            f"只保留出现恰好一次且绝对值小于 {k} 的值，按原顺序返回列表",
            f"retain values occurring exactly once whose absolute value is below {k}, returning a list in original order",
            lambda xs: [v for v in xs if abs(v) < k and xs.count(v) == 1],
        ),
    ]
    inputs.append(list(range(k + 4)))
    result = []
    for name, cn, en, oracle in specs:
        result.append(
            pair(
                f"用 Python 实现 {name}(xs)。xs 是整数列表，{cn}。只提交一个完整的纯函数，不要导入模块、使用 lambda 或定义嵌套函数。",
                f"Implement {name}(xs) in Python. Given an integer list, {en}. Submit one full pure function without imports, lambdas or nested functions.",
                None,
                "python_tests",
                format="coding",
                entry=name,
                inputs=[[v] for v in inputs],
                outputs=[oracle(v) for v in inputs],
                mode="function",
                family=name,
            )
        )
    return result
