"""An isolated inventory transfer with a real write conflict and a receipt check.

Only typed integers and a fixed SKU reach SQL parameters. No model-selected
file, database, SQL, network, process or shell access is provided.
"""

from __future__ import annotations

import copy
import json
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path


def prepare(case, scenario, fn):
    if (
        not isinstance(scenario, dict)
        or set(scenario) != {"sku", "available", "reserve", "change", "version"}
        or not isinstance(scenario["sku"], str)
        or not re.fullmatch("[A-Z][A-Z0-9-]{1,20}", scenario["sku"])
        or any(
            type(scenario[k]) is not int or not 1 <= scenario[k] <= 9999
            for k in ("available", "change", "reserve", "version")
        )
        or scenario["available"] <= scenario["reserve"] + scenario["change"]
    ):
        raise ValueError("Invalid workspace inventory")
    expected = scenario["available"] - scenario["reserve"] - scenario["change"]
    if type(case["expected"]) is not int or case["expected"] != expected:
        raise ValueError("Inconsistent workspace key")
    case.update(
        workspace=scenario,
        tools=[
            fn("inventory", "Read available units and revision from the working ledger.", sku="string"),
            fn(
                "move_units",
                "Transfer units from local stock using the last observed revision. On conflict re-read the ledger.",
                sku="string",
                revision="integer",
                units="integer",
            ),
            fn("receipt", "Verify the committed transfer using its ID.", receipt_id="string"),
        ],
    )


def _execute(db, scenario, op, args):
    code = scenario["sku"]
    available, revision = db.execute("select units,revision from stock").fetchone()
    if op == "inventory":
        if args != {"sku": code}:
            raise ValueError
        return dict(available=available, revision=revision)
    if op == "receipt":
        row = db.execute("select id,qty from receipt").fetchone()
        if not row or args != {"receipt_id": row[0]}:
            raise ValueError
        return dict(moved=row[1], remaining=available)
    if (
        op != "move_units"
        or args.get("sku") != code
        or set(args) != {"sku", "revision", "units"}
        or any(type(args[k]) is not int for k in ("revision", "units"))
        or args["revision"] != revision
        or args["units"] != available - scenario["reserve"]
    ):
        raise ValueError
    if revision == scenario["version"]:
        # A second customer's reservation wins the race before the compare-and-swap.
        with db:
            db.execute("update stock set units=units-?,revision=revision+1", (scenario["change"],))
    with db:
        updated = db.execute(
            "update stock set units=units-?,revision=revision+1 where revision=? and units>=?",
            (args["units"], revision, args["units"]),
        )
        if not updated.rowcount:
            return dict(error="revision_conflict", action="read inventory again")
        receipt = f"MV-{code}-{revision + 1}"
        db.execute("insert into receipt values(?,?)", (receipt, args["units"]))
    return dict(receipt_id=receipt)


def _script(scenario):
    sku = scenario["sku"]
    version = scenario["version"]
    initial = scenario["available"] - scenario["reserve"]
    yield "inventory", dict(sku=sku)
    yield "move_units", dict(sku=sku, units=initial, revision=version)
    yield "inventory", dict(sku=sku)
    yield "move_units", dict(sku=sku, units=initial - scenario["change"], revision=version + 1)
    yield "receipt", dict(receipt_id=f"MV-{sku}-{version + 2}")


def evaluate(case, chat, max_tokens, seed, synthetic, parse):
    scenario = case["workspace"]
    messages = [dict(role="user", content=case["prompt"])]
    calls = []
    details = dict(
        rubric="workspace",
        required_tools=5,
        matched_tools=0,
        conflict_seen=False,
        recovered=False,
        state_verified=False,
        language=case["language"],
        difficulty=case["difficulty"],
    )

    def outcome(reason):
        good = reason == "ok"
        return dict(
            passed=good,
            status="pass" if good else "fail",
            reason=reason,
            calls=calls,
            details=details,
            synthetic=synthetic,
        )

    seen = set()
    with tempfile.TemporaryDirectory(prefix="localbench-ledger-") as folder:
        path = Path(folder) / "ledger.sqlite3"
        with closing(sqlite3.connect(path)) as db:
            db.execute("create table stock(units integer,revision integer)")
            db.execute("create table receipt(id text primary key,qty integer)")
            db.execute("insert into stock values (?,?)", (scenario["available"], scenario["version"]))
            db.commit()
            for i, (op, params) in enumerate([*_script(scenario), (None, None)]):
                if synthetic:
                    tools = (
                        []
                        if op is None
                        else [
                            dict(
                                id=f"call_{i}",
                                type="function",
                                function=dict(name=op, arguments=json.dumps(params)),
                            )
                        ]
                    )
                    reply = dict(
                        text=str(case["expected"]) if op is None else "",
                        tool_calls=tools,
                        synthetic=True,
                        total_s=0.0,
                    )
                else:
                    reply = chat(
                        copy.deepcopy(messages),
                        max_tokens=max_tokens,
                        seed=seed,
                        tools=copy.deepcopy(case["tools"]),
                    )
                calls.append(reply)
                if reply.get("finish_reason") in ("length", "max_tokens", "limit"):
                    return outcome("output_limit")
                tools = reply.get("tool_calls") or []
                if op is None:
                    if (
                        tools
                        or not isinstance(reply.get("text"), str)
                        or reply["text"].strip() != str(case["expected"])
                    ):
                        return outcome("incorrect_receipt_answer")
                    break
                try:
                    if not isinstance(tools, list) or len(tools) != 1:
                        return outcome("expected_one_tool_call")
                    tool = tools[0]
                    ident = tool["id"]
                    fn = tool["function"]
                    if (
                        not isinstance(ident, str)
                        or not 0 < len(ident) <= 128
                        or ident in seen
                        or tool.get("type", "function") != "function"
                    ):
                        return outcome("invalid_call_id")
                    seen.add(ident)
                    if fn["name"] != op:
                        return outcome(
                            "recovery_step_required" if details["conflict_seen"] else "unexpected_operation"
                        )
                    arguments = fn["arguments"]
                    if isinstance(arguments, str):
                        arguments = parse(arguments)
                    if not isinstance(arguments, dict):
                        raise ValueError
                    result = _execute(db, scenario, op, arguments)
                except (TypeError, ValueError, KeyError, AttributeError, RecursionError):
                    return outcome("invalid_workspace_arguments")
                details["matched_tools"] += 1
                details["conflict_seen"] |= result.get("error") == "revision_conflict"
                details["recovered"] |= details["conflict_seen"] and "receipt_id" in result
                messages.extend(
                    [
                        dict(
                            role="assistant",
                            content=reply.get("text") or "",
                            tool_calls=[
                                dict(
                                    id=ident,
                                    type="function",
                                    function=dict(name=op, arguments=json.dumps(arguments)),
                                )
                            ],
                        ),
                        dict(role="tool", tool_call_id=ident, content=json.dumps(result)),
                    ]
                )
        # Reopen independently and verify persisted state, not the model's assertion.
        with closing(sqlite3.connect(path)) as db:
            state = db.execute("select units,revision from stock").fetchall()
            receipts = db.execute("select qty from receipt").fetchall()
            details["state_verified"] = state == [
                (scenario["reserve"], scenario["version"] + 2)
            ] and receipts == [(case["expected"],)]
        return outcome("ok" if details["recovered"] and details["state_verified"] else "wrong_final_state")
