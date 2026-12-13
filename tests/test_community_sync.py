"""Public issue reconciliation and independent review tests. All transport is local."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from localbench import community, community_review
from tests.test_community import fixture, issue


class PublicIndexTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.entry = self.home / "entry.json"

    def sample(self, number, rate=44):
        return issue(community.export(fixture(rate), self.entry)) | {
            "number": number,
            "updated_at": "2026-01-01T05:06:00Z",
            "created_at": "2026-01-01T05:05:00Z",
        }

    @patch.object(community, "_page")
    def test_more_than_250_increments_closure_edit_and_removal(self, page):
        records = [self.sample(i, 40 + i) for i in range(1, 302)]
        page.side_effect = lambda n: records[(n - 1) * 50 : n * 50]
        result = community.board(self.home, sync=True)
        self.assertEqual(len(result["entries"]), 301)
        self.assertEqual(page.call_count, 7)
        page.side_effect = None
        page.return_value = [
            records[0] | {"state": "closed"},
            records[1] | {"title": "irrelevant"},
            records[2] | {"body": "bad"},
        ]
        next_board = community.board(self.home, sync=True)
        self.assertEqual(next_board["sync_info"]["since"], "2026-01-01T05:05:00Z")
        self.assertEqual(len(next_board["entries"]), 298)
        self.assertEqual(next_board["rejected"], 1)
        # An empty incremental page is different from a full reconciliation.
        page.return_value = []
        self.assertEqual(
            community.board(self.home, sync=True)["entries"], next_board["entries"]
        )
        self.assertEqual(
            community.board(self.home, sync=True, full=True)["entries"], []
        )

    @patch.object(community, "_page")
    def test_atomic_recovery_and_same_score_republished(self, page):
        page.side_effect = RuntimeError("offline")
        with self.assertRaises(RuntimeError):
            community.board(self.home, sync=True)
        page.side_effect = None
        record = self.sample(1)
        page.return_value = [record, record | {"number": 2}]
        self.assertEqual(len(community.board(self.home, sync=True)["entries"]), 1)
        page.return_value = [record | {"state": "closed"}]
        (only,) = community.board(self.home, sync=True)["entries"]
        self.assertEqual(only["issue"], 2)
        page.side_effect = [
            [record | {"number": i, "state": "closed"} for i in range(1, 51)],
            RuntimeError("timed out"),
        ]
        with self.assertRaises(RuntimeError):
            community.board(self.home, sync=True)
        self.assertEqual(community.board(self.home)["entries"], [only])
        page.side_effect = None
        page.return_value = [record | {"number": i} for i in range(1, 51)]
        with self.assertRaisesRegex(RuntimeError, "重复页面"):
            community.board(self.home, sync=True)
        self.assertEqual(community.board(self.home)["entries"], [only])
        self.assertNotIn(
            b"private-author", (self.home / "community-public.sqlite3").read_bytes()
        )

    @unittest.skipIf(
        community.community_proof.Ed25519PublicKey is None, "cryptography required"
    )
    def test_signed_independent_decisions_and_appeal_separation(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import (
            Encoding,
            NoEncryption,
            PrivateFormat,
        )

        keys = []
        pins = []
        for i in range(3):
            key = Ed25519PrivateKey.generate()
            file = self.home / f"{i}.pem"
            file.write_bytes(
                key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
            )
            file.chmod(0o600)
            keys.append(file)
            pins.append(
                community.hashlib.sha256(
                    key.public_key().public_bytes_raw()
                ).hexdigest()
            )
        a = community.export(fixture(55), self.entry, sign_key=keys[0])["entry"]
        b = community.export(fixture(45), self.entry)["entry"]
        rows = community._rank(
            {
                "local": [],
                "github": [{"entry": a, "issue": 8}, {"entry": b, "issue": 9}],
            }
        )

        def proposal(action, by=1, previous=None):
            return community_review.signed_review(
                a["id"], action, 25, previous, keys[by]
            )

        def chain(*items):
            self.entry.write_text(json.dumps({"v": 1, "models": [], "reviews": items}))
            return community_review.load(self.entry)[0]

        decision = proposal("disputed")
        with (
            patch.dict(os.environ, LOCALBENCH_REVIEWERS=""),
            self.assertRaises(ValueError),
        ):
            chain(decision)
        with patch.dict(os.environ, LOCALBENCH_REVIEWERS=",".join(pins)):
            with self.assertRaises(ValueError):
                community_review.apply(rows, chain(proposal("reproduced", 0)))
            with self.assertRaises(ValueError):
                chain(decision | {"issue": 27})
            reviews = chain(decision)
            disputed, _ = community_review.apply([r.copy() for r in rows], reviews)
            self.assertEqual([r["rank"] for r in disputed], [None, 1])
            previous = reviews[a["id"]][-1]["id"]
            appeal = proposal("appealed", previous=previous)
            previous = chain(decision, appeal)[a["id"]][-1]["id"]
            with self.assertRaises(ValueError):
                chain(decision, appeal, proposal("upheld", 1, previous))
            restored = chain(decision, appeal, proposal("reinstated", 2, previous))
            self.assertEqual(community_review.apply(rows, restored)[0][0]["rank"], 1)
            active, history = community_review.apply(rows, chain(proposal("withdrawn")))
            self.assertEqual([r["id"] for r in active], [b["id"]])
            self.assertEqual(history, {})
