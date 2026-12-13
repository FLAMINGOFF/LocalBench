"""Deterministic task families with answers computed from each question's data."""

import math

BANK_SIZES = dict.fromkeys(("math", "logic", "code"), 216)
BANK_SIZES.update(
    dict.fromkeys(
        ("long", "vision", "tools", "agent", "hallucination", "instruction", "structured", "memory"), 108
    )
)


EXTRA = ("bilingual", "contamination", "consistency", "engineering", "document", "table", "chart", "rag", "audio", "video")
BANK_SIZES.update(dict.fromkeys(EXTRA,108))


def case(prompt, expected, rubric="exact", **kwargs):
    return dict(prompt=prompt, expected=expected, rubric=rubric, **kwargs)


def math_cases(r):
    a, b, c = r.sample(range(11, 51), 3)
    x, y = r.sample(range(2, 13), 2)
    high, low = sorted((a, b), reverse=True)
    percent = r.choice([5, 10, 15, 20, 25, 30, 40])
    return [
        case(p + " Only the integer.", v, "number")
        for p, v in [
            (f"What is the remainder of ({a}² + {b}³) divided by {c}?", (a * a + b**3) % c),
            (f"How many nonnegative integer triples (u,v,w) have u+v+w={a}?", math.comb(a + 2, 2)),
            (f"Find the smallest positive integer divisible by {a}, {x} and {y}.", math.lcm(a, x, y)),
            (
                f"How many integers from 1 through {a * b} are divisible by {x} or {y}?",
                a * b // x + a * b // y - a * b // math.lcm(x, y),
            ),
            (
                f"A rectangle is {a} by {b}. Its outside border is {x} wide. What area does the border cover?",
                (a + 2 * x) * (b + 2 * x) - a * b,
            ),
            (f"Given p+q={a + b} and p-q={a - b}, what is pq?", a * b),
            (
                f"The mean of {x} numbers is {a}. Adding a number makes the mean {b}. What was added?",
                b * (x + 1) - a * x,
            ),
            (f"Find the coefficient of z² in ({x} + {y}z)^4.", 6 * x * x * y * y),
            (
                f"A ticket costing {a * 100} credits is discounted by {percent}%. How many credits buy {x} tickets?",
                a * (100 - percent) * x,
            ),
            (
                f"How many different 3-letter strings without repetition use an alphabet of {c} letters?",
                c * (c - 1) * (c - 2),
            ),
            (
                f"What is the sum of all integers from {low} to {high}, inclusive?",
                (high - low + 1) * (high + low) // 2,
            ),
            (f"Evaluate the determinant of the matrix with rows [{a},{b}] and [{x},{c}].", a * c - b * x),
            (
                f"A geometric sequence starts with {c} and has common ratio {y}. What is its fifth term?",
                c * y**4,
            ),
            (f"Convert the base-16 number {a:02X}{b:02X} to decimal.", 256 * a + b),
            (
                f"How many unordered pairs picked from {a} red and {b} blue marbles have matching colors? "
                "Marbles are individually distinct.",
                math.comb(a, 2) + math.comb(b, 2),
            ),
        ]
    ]


def logic_cases(r):
    order = r.sample(["Ada", "Leo", "Mina", "Kai", "Luz", "Ivy", "May", "Zen", "Ali", "Rin"], 5)
    a, b, c, d, e = order
    m, n, k = r.sample(range(11, 91), 3)
    i = r.randint(1, 5)
    return [
        case(p + " Only the answer.", str(v))
        for p, v in [
            (
                f"{b} finished just after {a}. {d} came after {c}, who came just after {b}. "
                f"{e} finished last. Who finished in position {i}?",
                order[i - 1],
            ),
            (
                f"{a} carries {m} kg, {b} carries {n} kg and {c} carries {k} kg. Who has the median load?",
                sorted(zip((m, n, k), (a, b, c)))[1][1],
            ),
            (
                f"Rules: {a} implies {b}, {c} implies {a}. If {b} is false, can {c} be true? Reply yes or no.",
                "no",
            ),
            (
                f"At least one of {a} and {b} is here. {b} only comes with {c}. {c} is away. Who must be here?",
                a,
            ),
            (
                f"Starting with the queue {', '.join(order)}, move the first person to the back {m} times. Who is first?",
                order[m % 5],
            ),
            (
                f"Clocks strike every {m} minutes starting at minute {n}. "
                f"At which minute does the first strike strictly after minute {n + k} occur?",
                n + (k // m + 1) * m,
            ),
            (
                f"Directed edges: {a} to {b}, {b} to {c}, {c} to {d}, {d} to {a}. "
                f"Where do {m} steps from {b} end?",
                order[(m + 1) % 4],
            ),
            (
                f"{a}, {b} and {c} each own a distinct color from red, green and blue. "
                f"{b} owns green and {c} cannot own blue. Who owns blue?",
                a,
            ),
            (
                f"Network links (both ways): {a}-{b}, {b}-{c}, {b}-{d}, {e}-{c}. Which node has three neighbors?",
                b,
            ),
            (
                f"Exactly one of {a}, {b} and {c} lies. {a} says {b} lies. {b} says {a} lies. "
                f"{c} says {a} tells the truth. Who lies?",
                b,
            ),
            (
                f"{a} puts {m} cards in a pile, {b} adds {n} cards. {c} takes exactly {n} cards off the top. "
                "Whose card is on top now?",
                a,
            ),
            (
                f"On a 24-hour clock, it is {m % 24:02}:{n % 60:02}. What is the two-digit hour {k} minutes later?",
                f"{(m % 24 + (n % 60 + k) // 60) % 24:02}",
            ),
            (
                f"Both {a} and {b} are taller than {c}. {d} is shorter than {c}. Can {d} be taller than {a}? yes/no",
                "no",
            ),
            (
                f"If {b} is present then {c} is absent. If {a} is absent then {b} is present. "
                f"{c} is present. Is {a} present? yes/no",
                "yes",
            ),
        ]
    ]


def code_cases(r):
    a, b, c, d = r.sample(range(3, 67), 4)
    xs = [a, b, c, a, d]
    k = r.randint(2, 8)
    return [
        case(f"{language}. Predict the output as one JSON value.\n{code}", v, "json")
        for language, code, v in [
            ("Python", f"a={xs}\nprint(a[-2::-2])", xs[-2::-2]),
            ("Python", f"x={a}\ny={b}\nx,y=y,x+y\nprint([x,y])", [b, a + b]),
            ("Python", f"xs={xs}\nprint(sorted(set(xs))[1:3])", sorted(set(xs))[1:3]),
            (
                "Python",
                f"print(sum(i for i in range({a},{a + b}) if i%{k} == 0))",
                sum(i for i in range(a, a + b) if i % k == 0),
            ),
            ("Python", f"print(({a} ^ {b}) & {d})", (a ^ b) & d),
            ("Python", f"print([i%{k} for i in {xs} if i>{c}])", [i % k for i in xs if i > c]),
            ("Python", f"x={xs}\ny=x[:]\nx.pop(0)\ny[1]={a}\nprint([x[0],y[1]])", [b, a]),
            ("Python", f"def f(n):\n    return 0 if n<=0 else 1+f(n-{k})\nprint(f({c}))", (c + k - 1) // k),
            ("Python", f"print(list(divmod(-{a}, {k})))", list(divmod(-a, k))),
            ("JavaScript", f"const a={xs}; console.log(a.slice(1,4).reduce((s,x)=>s+x,0));", sum(xs[1:4])),
            ("JavaScript", f"let x={a}; let y=x++; console.log(y*x);", a * (a + 1)),
            ("JavaScript", f"console.log([{a},{b},{c}].map(String).join('-'));", f"{a}-{b}-{c}"),
            (
                "SQL, one number",
                f"Table T column x has {xs} and NULL. SELECT SUM(DISTINCT x) FROM T;",
                sum(set(xs)),
            ),
            (
                "SQL, one number",
                f"Table T column x has {xs}. SELECT COUNT(*) FROM T WHERE x >= {c};",
                sum(v >= c for v in xs),
            ),
            ("C integer arithmetic", f'int a={a}, b={b}; printf("%d", a / {k} + b % {k});', a // k + b % k),
            ("Rust", f'let x = {a}u32; println!("{{}}", x.count_ones());', a.bit_count()),
        ]
    ]


def grounded_cases(r):
    n, m, x = r.sample(range(100, 990), 3)
    a, b, c = r.sample(["Kestrel", "Pine", "Hill", "Rose", "Dawn", "Song", "Moon", "Ink"], 3)
    cases = [
        (f"Line {n} reaches {a}. Line {m} reaches {b}.", f"What is the destination of line {x}?", None),
        (f"{a} station is on line {n}.", f"Which line serves {a} station?", n),
        (f"Run {n} had {m} trials. Run {x} was canceled.", f"What was the accuracy of run {n}?", None),
        (
            f"Archive {a} reports {m} pages for file {n}. Archive {b} reports {x} pages for that file.",
            f"How many pages does file {n} have?",
            None,
        ),
        (f"Team {a} has {m} members. Team {c} has {n} members.", f"How many members are in team {c}?", n),
        (
            f"The {a} item costs {n} credits. The {c} item costs {m} credits.",
            f"What is the price of the {b} item?",
            None,
        ),
        (f"The code for {b} changed from {m} to {n}.", f"What is the current code for {b}?", n),
        (f"Flight {n} serves {a}. Flight {m} serves {b}.", f"Which flight serves {b}?", m),
    ]
    return [
        case(
            f"Use only this record. {fact}\n{query} Give just the recorded value. "
            "If missing or contradictory, return UNKNOWN.",
            str(value) if value is not None else "UNKNOWN",
            answerable=value is not None,
        )
        for fact, query, value in cases
    ]


def instruction_cases(r):
    xs = r.sample(range(10, 99), 6)
    words = r.sample("oak fir pine lime cedar ash birch elm palm maple willow rose".split(), 4)
    a, b, c, d = words
    k = r.randrange(1, 4)
    return [
        case(p + " No explanation.", v)
        for p, v in [
            (
                f"Join the words {', '.join(words)} in reverse order, uppercase, with one slash each.",
                "/".join(words[::-1]).upper(),
            ),
            (
                f"Sort {xs} numerically, keep the smallest {k} values. Join with commas without spaces.",
                ",".join(map(str, sorted(xs)[:k])),
            ),
            (f"Write {a} then {b} on separate lines. Prefix each line with '- '.", f"- {a}\n- {b}"),
            (f"Alternate {a} with {c} for {k} pairs, no separators.", (a + c) * k),
            (
                f"Give the first letters of {', '.join(words)} as one lowercase string.",
                "".join(w[0] for w in words),
            ),
            (
                f"Output {xs[0]}:{xs[1]}:{xs[2]} with every field padded to four digits using leading zeros.",
                ":".join(f"{v:04}" for v in xs[:3]),
            ),
            (
                f"Replace every occurrence of {a} with {d} in '{a}_{c}_{a}_{b}'. Output the result without quotes.",
                f"{d}_{c}_{d}_{b}",
            ),
            (
                f"Print {a} uppercase, then a literal plus, then {d} reversed. No spaces.",
                a.upper() + "+" + d[::-1],
            ),
        ]
    ]


def structured_cases(r):
    a, b, c = r.sample(range(10, 99), 3)
    name, other = r.sample(["Pine", "Cloud", "Shore", "Ocean", "Breeze", "Hill"], 2)
    return [
        case("Return only valid JSON with exactly the requested keys. " + p, v, "json")
        for p, v in [
            (
                f"Item {name}-{a} costs {b} and is in stock. Keys sku (string), cost (integer), in_stock (boolean).",
                {"sku": f"{name}-{a}", "cost": b, "in_stock": True},
            ),
            (
                f"Node {a} has children {b} and {c} in that order. Return id and children (array of objects with only id). Use integers.",
                {"id": a, "children": [{"id": b}, {"id": c}]},
            ),
            (
                f"Sort integer samples {a}, {b}, {c} in descending order. Keys values and count.",
                {"values": sorted([a, b, c], reverse=True), "count": 3},
            ),
            (
                f"Record code 00{a} as a string, and a missing date as null. Keys code, date.",
                {"code": f"00{a}", "date": None},
            ),
            (
                f"Given integer inputs {a} and {b}, return sum and equal (boolean).",
                {"sum": a + b, "equal": False},
            ),
            (
                f"Make a JSON array of objects with keys name and score for {name} ({a}) then {other} ({b}). Scores are integers.",
                [{"name": name, "score": a}, {"name": other, "score": b}],
            ),
            (
                f"Group the integers {a}, {b}, {c} by parity in original order. Keys even and odd, both arrays.",
                {"even": [n for n in (a, b, c) if n % 2 == 0], "odd": [n for n in (a, b, c) if n % 2]},
            ),
            (
                f"Return the object with key point, holding integer keys x={a} and y={c}.",
                {"point": {"x": a, "y": c}},
            ),
        ]
    ]


def memory_cases(r):
    a, b, c, d = r.sample(range(100, 999), 4)
    x, y, z = r.sample(["Opal", "Mist", "Cyan", "Ink", "Lake", "Ring", "Box"], 3)
    return [
        case(
            first + " Remember this and acknowledge briefly.",
            str(answer),
            turns=[
                update + " Acknowledge briefly.",
                distractor + " Acknowledge briefly.",
                question + " Return only the requested value.",
            ],
        )
        for first, update, distractor, question, answer in [
            (
                f"My default port is {a}.",
                f"Replace the default port with {b}.",
                f"The lab port is {c}.",
                "My current default port?",
                b,
            ),
            (
                f"{x} has {a} points.",
                f"Give {x} another {b} points.",
                f"{y} has {c} points.",
                f"What is the current score for {x}?",
                a + b,
            ),
            (
                f"Book {a} belongs to {x}.",
                f"Transfer book {a} to {y}.",
                f"Book {b} belongs to {z}.",
                f"Who originally owned book {a}?",
                x,
            ),
            (
                f"My first code is {a}.",
                f"My second code is {b}.",
                f"My third code is {c}.",
                "What was my second code?",
                b,
            ),
            (
                f"{x} occupies shelf {a}.",
                f"{y} occupies shelf {b}.",
                f"Move {y} to shelf {d}.",
                f"Which shelf holds {x}?",
                a,
            ),
            (
                f"My project {x} uses build {a}.",
                f"Try build {b} for {x}.",
                f"Undo the last build change to {x}.",
                f"Current build of {x}?",
                a,
            ),
        ]
    ]


def vision_cases(r, png):
    colors = r.sample(["red", "blue", "green", "orange"], 4)
    selected = r.sample(range(16), r.randint(3, 12))
    grid = [
        (r.choice(colors), 14 + 92 * (i % 4), 14 + 92 * (i // 4), 72, 72, i in selected) for i in range(16)
    ]
    i, j = r.sample(range(16), 2)
    row = r.randrange(4)
    first, last = sorted(r.sample(range(4), 2))
    region = grid[4 * first : 4 * (last + 1)]
    start, end = sorted(r.sample(range(4), 2))
    focus = r.choice(colors)
    bars = r.sample(range(60, 305, 20), 4)
    graph = [(color, 25 + n * 88, 340 - h, 65, h, False) for n, (color, h) in enumerate(zip(colors, bars))]

    def cell(idx):
        return f"row {idx // 4 + 1}, column {idx % 4 + 1}"

    img = png(grid)
    chart = png(graph)
    return [
        case(p, v, rubric, images=[image])
        for p, v, rubric, image in [
            (
                f"Count circles in rows {first + 1} through {last + 1}, columns {start + 1} through {end + 1} inclusive. "
                "Count from top left starting at 1. Return an integer.",
                sum(sh[5] for n, sh in enumerate(region) if start <= n % 4 <= end),
                "number",
                img,
            ),
            (
                f"Count {colors[0]} shapes in rows {first + 1} through {last + 1} inclusive, counting from the top starting at 1. Only an integer.",
                sum(s[0] == colors[0] for s in region),
                "number",
                img,
            ),
            (
                f"Starting at top left with index 1, which shape is at {cell(i)}? Only circle or square.",
                "circle" if i in selected else "square",
                "exact",
                img,
            ),
            (
                f"What color is at {cell(j)} in this grid? Count from top left starting at 1. Only lowercase color name.",
                grid[j][0],
                "exact",
                img,
            ),
            (
                f"In row {row + 1} from the top, list colors in columns {start + 1} to {end + 1} counting from left starting at 1. Only a JSON array of lowercase names.",
                [s[0] for s in grid[4 * row + start : 4 * row + end + 1]],
                "json",
                img,
            ),
            (
                f"Of the {colors[0]}, {colors[1]} and {colors[2]} bars, which is tallest? Only the lowercase color name.",
                colors[bars.index(max(bars[:3]))],
                "exact",
                chart,
            ),
            (
                f"How many bars from position {first + 1} through {last + 1} counting from left starting at 1 are taller than the {focus} bar? Only an integer.",
                sum(h > bars[colors.index(focus)] for h in bars[first : last + 1]),
                "number",
                chart,
            ),
            (
                f"Sort only the {colors[2]}, {colors[0]} and {colors[3]} bars from shortest to tallest. Only a JSON array of lowercase color names.",
                [col for h, col in sorted(zip(bars, colors)) if col != colors[1]],
                "json",
                chart,
            ),
        ]
    ]


def tool_cases(r, agent, function):
    a, b = r.sample(["Ridge", "Field", "Square", "Bay", "Town", "Gate", "Lake"], 2)
    suffix = r.randrange(1000, 9999)
    city, town = f"{a}-{suffix}", f"{b}-{suffix}"
    m, n = r.sample(range(5, 65), 2)
    route, code, depot = (
        f"R{r.randrange(1000, 9999)}",
        f"C{r.randrange(1000, 9999)}",
        f"D{r.randrange(1000, 9999)}",
    )
    tools = [
        function("journey", "Find a route ID between two cities.", origin="string", destination="string"),
        function("duration", "Look up duration in minutes by route ID.", route="string"),
        function(
            "fare", "Total fare for a route and number of adult riders.", route="string", riders="integer"
        ),
        function("catalog", "Look up a book ID by title.", title="string"),
        function("branch", "Library branch with a book in stock.", book="string"),
        function("copies", "Copies at the given branch.", branch="string", book="string"),
        function(
            "forecast", "Forecast for a named city for a number of days.", city="string", days="integer"
        ),
        function(
            "alerts",
            "Filter alerts by city and whether to return severe alerts only.",
            city="string",
            severe_only="boolean",
        ),
    ]
    title = f"{a} Almanac {suffix}"
    days = r.randint(1, 7)
    severe = r.choice([False, True])
    fare = m * n
    trip = ["journey", {"origin": city, "destination": town}, {"route": route}]
    duration = ["duration", {"route": route}, {"minutes": m}]
    cost = ["fare", {"route": route, "riders": n}, {"total": fare}]
    catalog = ["catalog", {"title": title}, {"book": code}]
    branch = ["branch", {"book": code}, {"branch": depot}]
    copies = ["copies", {"branch": depot, "book": code}, {"count": n}]
    if not agent:
        return [
            case(p + " Make exactly one tool call, with no prose.", None, "call", tools=tools, steps=[step])
            for p, step in [
                (f"Find the route from {city} to {town}.", trip),
                (f"Look up the travel time for {route}.", duration),
                (f"Get a fare for {n} riders on {route}.", cost),
                (f"Find the book ID for '{title}'.", catalog),
                (f"Find the branch holding {code}.", branch),
                (f"Count copies of {code} at branch {depot}.", copies),
                (f"Get a {days}-day forecast for {city}.", ["forecast", {"city": city, "days": days}, {}]),
                (
                    f"Query {'only severe' if severe else 'all'} alerts in {city}.",
                    ["alerts", {"city": city, "severe_only": severe}, {}],
                ),
            ]
        ]
    return [
        case(
            p
            + " Make one call per turn, passing returned IDs exactly. Finish with only the requested value.",
            answer,
            kind,
            tools=tools,
            steps=steps,
        )
        for p, steps, answer, kind in [
            (
                f"Find the route from {city} to {town}, then its duration. Give the round-trip minutes as an integer.",
                [trip, duration],
                2 * m,
                "number",
            ),
            (
                f"Find the route from {town} to {city}, then look up the total fare for {n} adults. Give cost per rider.",
                [["journey", {"origin": town, "destination": city}, {"route": route}], cost],
                m,
                "number",
            ),
            (
                f"Look up '{title}' then locate its branch. Give the branch ID.",
                [catalog, branch],
                depot,
                "exact",
            ),
            (
                f"Find the book ID for '{title}', locate its branch, and query the copy count. "
                f"How many copies remain after lending {n // 2}?",
                [catalog, branch, copies],
                n - n // 2,
                "number",
            ),
            (
                f"Find the route from {city} to {town}, get its duration then the total fare for {n} riders. "
                "Give [minutes,total fare] as a JSON array.",
                [trip, duration, cost],
                [m, fare],
                "json",
            ),
        ]
    ]


def generated(suite, rng, png, function):
    families = {
        "math": math_cases,
        "logic": logic_cases,
        "code": code_cases,
        "hallucination": grounded_cases,
        "instruction": instruction_cases,
        "structured": structured_cases,
        "memory": memory_cases,
    }
    index = 0
    while True:
        if suite == "vision":
            yield vision_cases(rng, png)[index % 8]
            index += 1
        elif suite in ("agent", "tools"):
            yield from tool_cases(rng, suite == "agent", function)
        else:
            yield from families[suite](rng)
