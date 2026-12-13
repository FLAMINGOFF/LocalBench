"""Original bitmap digits for offline OCR; no font or image dependencies."""

from .task_reasoning import pair

_DIGITS = ("75557", "26227", "71747", "71717", "55711", "74717", "74757", "71111", "75757", "75717")


def _number(shapes, number, x, y, scale, color):
    for j, ch in enumerate(str(number)):
        for row, bits in enumerate(_DIGITS[int(ch)]):
            for col in range(3):
                if int(bits) & (4 >> col):
                    shapes.append((color, x + (4 * j + col) * scale, y + row * scale, scale, scale, False))


def ocr(r, png):
    labels = r.sample(range(100, 999), 5)
    nums = r.sample(range(1000, 9999), 5)
    shapes = []
    for i, (code, n) in enumerate(zip(labels, nums)):
        _number(shapes, code, 32, 25 + 69 * i, 8, "blue")
        _number(shapes, n, 185, 25 + 69 * i, 8, "green")
        shapes.append(("orange", 24, 81 + 69 * i, 324, 2, False))
    images = [png(shapes)]
    a, b, c = labels[:3]
    x, y, z = nums[:3]
    return [
        pair(
            f"查蓝色编号 {a} 右侧的绿色数字。",
            f"Read the green number to the right of blue code {a}.",
            x,
            images=images,
        ),
        pair(
            f"查绿色数值 {y} 左边的蓝色编号。",
            f"Find the blue code to the left of green value {y}.",
            b,
            images=images,
        ),
        pair(
            f"按编号 {c}、{a} 的顺序给出对应绿色数值，只输出 JSON 数组。",
            f"Read green values for codes {c} then {a}. Only a JSON array.",
            [z, x],
            "json",
            images=images,
        ),
        pair(
            f"绿色数值大于 {y} 的有几项？",
            f"How many green values are strictly greater than {y}?",
            sum(v > y for v in nums),
            images=images,
        ),
        pair(
            f"求编号 {a} 和 {b} 对应的绿色数值之和。",
            f"Sum the green values for codes {a} and {b}.",
            x + y,
            images=images,
        ),
        pair(
            f"编号 {b} 和 {c} 对应的绿色数值之差的绝对值是多少？",
            f"Find the absolute difference of green values for {b} and {c}.",
            abs(y - z),
            images=images,
        ),
    ]


def chart(r, png):
    h = r.sample(range(11, 68), 5)
    labels = r.sample(range(11, 99), 5)
    colors = r.sample(["blue", "orange", "red", "green"], 4) + ["blue"]
    shapes = [("blue", 12, 312, 360, 3, False)]
    for i, (label, amount) in enumerate(zip(labels, h)):
        x = 24 + i * 71
        top = 312 - amount * 4
        shapes.append((colors[i], x, top, 50, amount * 4, False))
        _number(shapes, label, x + 7, 329, 5, "blue")
        _number(shapes, amount, x + 7, top - 34, 5, "green")
    images = [png(shapes)]
    a, b, c, d, e = labels
    cn = "绿字为数值，横轴标注为编号。"
    en = "Green numbers are values. The horizontal axis gives IDs. "
    return [
        pair(cn + cq, en + eq, answer, kind, images=images)
        for cq, eq, answer, kind in [
            (f"读出 {a} 号柱的值。", f"Value of bar {a}?", h[0], "number"),
            (
                f"{b} 和 {c} 中较高的柱编号是多少？",
                f"Give the ID of the taller bar between {b} and {c}.",
                b if h[1] > h[2] else c,
                "number",
            ),
            (
                f"值比 {d} 号高的有几个？",
                f"How many bars are taller than {d}?",
                sum(x > h[3] for x in h),
                "number",
            ),
            (f"{e} 和 {a} 的总值？", f"Sum the values of {e} and {a}.", h[4] + h[0], "number"),
            (
                f"{b}、{d}、{e} 三个编号按值递增排序，只给 JSON 数组。",
                f"Sort IDs {b}, {d}, {e} by increasing value. Only a JSON array.",
                sorted([b, d, e], key=lambda i: h[labels.index(i)]),
                "json",
            ),
            (
                f"{c}、{a}、{d} 三个值的极差是多少？",
                f"Give the range (max minus min) of {c}, {a}, {d}.",
                max(h[2], h[0], h[3]) - min(h[2], h[0], h[3]),
                "number",
            ),
        ]
    ]


def vision(r, png):
    colors = ["blue", "orange", "red", "green"]
    grid = [
        (r.choice(colors), 12 + 92 * (i % 4), 12 + 92 * (i // 4), 72, 72, r.choice([True, False]))
        for i in range(16)
    ]
    i, j = r.sample(range(16), 2)
    a, b = sorted(r.sample(range(4), 2))
    k = r.randrange(4)
    image = png(grid)
    color = r.choice(colors)
    cn = "左上角为第 1 行第 1 列。"
    en = "Top left is row 1, column 1. "
    return [
        pair(cn + zh, en + eng, v, kind, images=[image])
        for zh, eng, v, kind in [
            (
                f"第 {a + 1} 至 {b + 1} 行有几个 {color} 图形？",
                f"How many {color} shapes in rows {a + 1} to {b + 1} inclusive?",
                sum(g[0] == color for g in grid[a * 4 : b * 4 + 4]),
                "number",
            ),
            (
                f"第 {i // 4 + 1} 行第 {i % 4 + 1} 列的颜色是什么？只写小写英文颜色。",
                f"Color at row {i // 4 + 1}, column {i % 4 + 1}? Lowercase English color only.",
                grid[i][0],
                "exact",
            ),
            (
                f"第 {k + 1} 列从第 {a + 1} 至 {b + 1} 行有几个圆？",
                f"How many circles in column {k + 1} from row {a + 1} to {b + 1} inclusive?",
                sum(grid[4 * t + k][5] for t in range(a, b + 1)),
                "number",
            ),
            (
                f"第 {j // 4 + 1} 行第 {j % 4 + 1} 列是圆还是方形？只答 circle 或 square。",
                f"Shape at row {j // 4 + 1}, column {j % 4 + 1}? Only circle or square.",
                "circle" if grid[j][5] else "square",
                "exact",
            ),
            (
                f"给出第 {k + 1} 行从第 {a + 1} 到 {b + 1} 列的颜色，只写小写英文 JSON 数组。",
                f"Give colors in row {k + 1}, columns {a + 1} through {b + 1}, as a lowercase English JSON array only.",
                [s[0] for s in grid[k * 4 + a : k * 4 + b + 1]],
                "json",
            ),
            (
                f"从第 {a + 1} 到 {b + 1} 列，有几个不是 {color} 的圆？",
                f"From column {a + 1} through {b + 1}, how many circles are not {color}?",
                sum(g[5] and g[0] != color for t, g in enumerate(grid) if a <= t % 4 <= b),
                "number",
            ),
        ]
    ]
