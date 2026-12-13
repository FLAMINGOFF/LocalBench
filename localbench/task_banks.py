"""Bank sizes count individual language realizations, not independent pairs."""

import hashlib

EXTRA = (
    "bilingual",
    "contamination",
    "consistency",
    "engineering",
    "document",
    "table",
    "chart",
    "rag",
    "audio",
    "video",
    "reading",
    "culture",
    "ocr",
    "english",
    "coding",
    "multitool",
)
BANK_SIZES = dict.fromkeys(("vision", "tools", "structured", "memory", *EXTRA), 108)
BANK_SIZES.update(
    dict.fromkeys(
        ("math", "logic", "reading", "culture", "chart", "ocr", "hallucination", "instruction", "coding"),
        1008,
    )
)
BANK_SIZES.update(english=1080, long=864, rag=648, multitool=648, engineering=432, agent=432, code=504)


def case(prompt, expected, rubric="exact", **kwargs):
    return dict(prompt=prompt, expected=expected, rubric=rubric, **kwargs)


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


def _candidates(suite, r, png, function):
    from . import (
        task_images,
        task_lab,
        task_reasoning,
        task_retrieval,
        task_text,
        task_workflow,
    )

    if suite == "culture":
        pairs = list(task_text.culture(r))
        r.shuffle(pairs)
        yield from pairs
        return
    if suite == "rag":
        yield from task_retrieval.builtins(r)
        return
    methods = dict(
        math=task_reasoning.arithmetic,
        logic=task_reasoning.logical,
        code=task_reasoning.tracing,
        coding=task_reasoning.coding,
        reading=task_text.reading,
        hallucination=task_workflow.grounded,
        instruction=task_workflow.instruction,
        memory=task_workflow.memory,
        structured=task_workflow.structured,
    )
    index = 0
    while True:
        if suite in methods:
            items = methods[suite](r)
        elif suite in ("chart", "ocr", "vision"):
            items = getattr(task_images, suite)(r, png)
            if suite == "vision":
                items[0], items[1] = items[1], items[0]
        elif suite in ("tools", "agent", "multitool"):
            items = task_workflow.workflow(r, suite, function)
        elif suite == "english":
            for item in task_text.english(r):
                yield (item,)
            continue
        else:
            level = ("easy", "medium", "hard")[index % 3]
            variation = index // 3

            def generate(zh):
                if suite == "engineering":
                    return task_lab._engineering(r, level, zh, variation)
                if suite in ("contamination", "consistency"):
                    return task_lab._probe(r, level, zh, suite == "contamination")
                if suite == "audio":
                    return task_lab._audio(r, level, zh)
                if suite == "video":
                    return task_lab._visual(r, level, zh, png, True)
                if suite in ("document", "table"):
                    return task_lab._document(r, level, zh, suite == "table")
                raise ValueError("unexpected suite")

            state = r.getstate()
            cn = generate(True)
            r.setstate(state)
            en = generate(False)
            for item in (cn, en):
                item.update(
                    difficulty=level,
                    family=f"{suite}-{level}" + (f"-{variation % 3}" if suite == "engineering" else ""),
                )
            index += 1
            yield cn, en
            continue
        # Interleave levels before sampling so that small runs exercise more than one operation.
        indices = range(len(items))
        if suite not in ("hallucination", "agent", "multitool"):
            width = (len(items) + 2) // 3
            indices = sorted(indices, key=lambda j: j % width)
        for j in indices:
            pair = items[j]
            for item in pair:
                item.setdefault("family", f"{suite}-{j + 1}")
                item.setdefault("difficulty", ("easy", "medium", "hard")[3 * j // len(items)])
            yield pair


def generated(suite, rng, png, function):
    from .parallel_text import cases as parallel_cases

    if suite == "bilingual":
        yield from parallel_cases()
        return
    seen = set()
    n = 0
    deferred = []
    for items in _candidates(suite, rng, png, function):
        keys = [hashlib.sha256(" ".join(item["prompt"].split()).encode()).digest() for item in items]
        if any(k in seen for k in keys):
            continue
        seen.update(keys)
        n += 1
        for item, language in zip(items, ("zh", "en")):
            if suite == "english":
                yield item
                continue
            item.update(language=language, pair=f"{suite}-{n:04d}")
            if suite == "hallucination" and language == "en":
                deferred.append(item)
            else:
                yield item
        if len(deferred) == 2:
            yield from deferred
            deferred.clear()
