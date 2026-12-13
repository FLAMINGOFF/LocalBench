"""Signed public decisions, independent of the self-report's signature.

A maintainer merges review proposals into the registry. Every decision names a
public evidence issue. The verifier never accepts a self-signed endorsement.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import os
import re
from pathlib import Path

from . import community, community_proof

ACTIONS = ("reproduced", "disputed", "appealed", "upheld", "reinstated", "withdrawn")
_ALLOWED = {
    None: {"reproduced", "disputed", "withdrawn"},
    "reproduced": {"disputed", "withdrawn"},
    "disputed": {"appealed", "upheld", "reinstated", "withdrawn"},
    "appealed": {"upheld", "reinstated", "withdrawn"},
    "upheld": {"appealed", "withdrawn"},
    "reinstated": {"reproduced", "disputed", "withdrawn"},
    "withdrawn": set(),
}


def fingerprint(signature):
    return hashlib.sha256(base64.b64decode(signature["key"], validate=True)).hexdigest()


def signed_review(target, action, issue, previous, key):
    body = {"target": target, "action": action, "issue": issue, "previous": previous}
    proof = community_proof.sign(key, community._digest(["review-v1", body]))
    return {**body, "signature": proof}


def _review(item, trusted):
    if (
        not isinstance(item, dict)
        or set(item) != {"target", "issue", "previous", "signature", "action"}
        or not community._sha(item["target"])
        or item["action"] not in ACTIONS
        or not community._integer(item["issue"], 1, 2**31)
        or (item["previous"] is not None and not community._sha(item["previous"]))
    ):
        raise ValueError("复核记录格式无效")
    payload = {k: v for k, v in item.items() if k != "signature"}
    digest = community._digest(["review-v1", payload])
    check = community_proof.verify(
        {"v": 3, "id": digest, "signature": item["signature"]}
    )
    if (
        check not in {"trusted", "signed"}
        or fingerprint(item["signature"]) not in trusted
    ):
        raise ValueError("复核证书未通过独立密钥校验")
    return dict(item, reviewer=fingerprint(item["signature"]), id=digest)


def load(path):
    registry = community._read(path)
    if (
        not isinstance(registry, dict)
        or registry.keys() != {"v", "reviews", "models"}
        or registry["v"] != 1
        or not isinstance(registry["reviews"], list)
        or not isinstance(registry["models"], list)
    ):
        raise ValueError("复核库格式无效")
    trusted = {
        key.strip().lower() for key in os.getenv("LOCALBENCH_REVIEWERS", "").split(",")
    }
    reviews = {}
    for item in registry["reviews"]:
        decision = _review(item, trusted)
        chain = reviews.setdefault(decision["target"], [])
        prior = chain[-1] if chain else {}
        if (
            decision["previous"] != prior.get("id")
            or decision["action"] not in _ALLOWED[prior.get("action")]
            or (
                prior.get("action") == "appealed"
                and decision["reviewer"]
                in {
                    r["reviewer"]
                    for r in chain
                    if r["action"] in {"disputed", "upheld"}
                }
            )
        ):
            raise ValueError("无效的复核顺序或申诉复核人")
        chain.append(decision)
    models = {}
    for model in registry["models"]:
        if (
            not isinstance(model, dict)
            or set(model) != {"digest", "version", "license", "issue"}
            or not community._sha(model["digest"])
            or model["digest"] in models
            or not community._integer(model["issue"], 1, 2**31)
            or not all(
                isinstance(model[k], str)
                and re.fullmatch(r"[a-zA-Z0-9._+-]{1,80}", model[k])
                for k in ("license", "version")
            )
        ):
            raise ValueError("模型版本或授权信息缺少可核验的资料")
        models[model["digest"]] = model
    return reviews, models


def apply(records, reviews):
    """Filter withdrawals, preserve flags, and never lift a technical exclusion."""
    published = []
    chains = {}
    for row in records:
        chain = reviews.get(row["id"])
        if chain:
            if chain[-1]["action"] == "withdrawn":
                continue
            if row.get("signature") and fingerprint(row["signature"]) in {
                r["reviewer"] for r in chain
            }:
                raise ValueError("签名者不能复核自己的成绩")
            if any(r["issue"] == row["issue"] for r in chain):
                raise ValueError("复核证据必须来自独立议题")
            chains[row["id"]] = chain
            if chain[-1]["action"] in ("disputed", "appealed", "upheld"):
                row = {
                    **row,
                    "flags": [*row["flags"], "review_pending"],
                    "review": "flagged",
                    "rank": None,
                }
        published.append(row)
    # Recompute competition ranks after removals, retaining ties.
    positions = {}
    for row in published:
        if row["rank"] is not None:
            count, rate, rank = positions.get(row["cohort"], (0, None, 0))
            if rate != row["generation_tps"]:
                rank = count + 1
            row["rank"] = rank
            positions[row["cohort"]] = (count + 1, row["generation_tps"], rank)
    return published, chains


def main():
    parser = argparse.ArgumentParser(
        description="Sign an independent review proposal locally"
    )
    parser.add_argument("target")
    parser.add_argument("action", choices=ACTIONS)
    parser.add_argument("--issue", type=int, required=True)
    parser.add_argument("--previous")
    parser.add_argument("--sign-key", type=Path, required=True)
    args = parser.parse_args()
    if (
        not community._sha(args.target)
        or not 0 < args.issue <= 2**31
        or (args.previous and not community._sha(args.previous))
    ):
        parser.error("Expected a 64-character digest and a positive issue number")
    print(
        community._json(
            signed_review(
                args.target, args.action, args.issue, args.previous, args.sign_key
            )
        )
    )


if __name__ == "__main__":
    main()
