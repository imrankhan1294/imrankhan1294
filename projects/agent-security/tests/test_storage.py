import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from scopeindex.cli import ingest, search
from toolgate.ledger import Store, initialize


class StorageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        initialize(self.root/"state")
        self.store = Store(self.root/"state")

    def test_claim_once_under_contention(self):
        ticket = self.store.ticket("digest", {}, 60)
        self.store.decide(ticket, True)
        with ThreadPoolExecutor(12) as pool:
            results = list(pool.map(lambda _: self.store.begin_dispatch(
                "digest", "run", "tool", ticket), range(30)))
        self.assertEqual(results.count(True), 1)
        self.assertEqual(self.store.verify()["seq"], 32)

    def test_ceiling_persists_concurrently(self):
        with ThreadPoolExecutor(12) as pool:
            values = list(pool.map(lambda i: self.store.admit("run", 5, 4, str(i)), range(30)))
        self.assertEqual(sum(values), 5)
        self.assertFalse(Store(self.root/"state").admit("run", 999, 999, "new"))

    def test_ttl_and_wrong_binding(self):
        with patch("toolgate.ledger.time.time", return_value=1000):
            ticket = self.store.ticket("binding", {}, 2)
            self.store.decide(ticket, True)
            self.assertFalse(self.store.begin_dispatch("other", "run", "tool", ticket))
        with patch("toolgate.ledger.time.time", return_value=1002):
            self.assertFalse(self.store.begin_dispatch("binding", "run", "tool", ticket))

    def test_audit_prefix_and_truncation(self):
        self.store.record("first")
        first = self.store.verify()
        self.store.record("second")
        second = self.store.verify(first)
        with self.store.transaction() as db:
            db.execute("DELETE FROM events WHERE seq=2")
        with self.assertRaises(ValueError):
            self.store.verify(second)
        self.assertEqual(self.store.verify(first), first)
        with self.store.transaction() as db:
            db.execute("UPDATE events SET body='{}'")
        with self.assertRaises(ValueError):
            self.store.verify()

    def test_atomic_ingestion_and_revocation(self):
        path = self.root/"index.db"
        db = sqlite3.connect(path)
        self.addCleanup(db.close)
        snapshot = {"tenant": "north", "revision": 1, "members": {"a": ["ops"]},
                    "documents": [{"id": "record", "body": "release checklist", "acl": {"ops": "allow", "hold": "deny"}}]}
        ingest(db, snapshot)
        ingest(db, {**snapshot, "tenant": "south",
               "documents": [{"id": "record", "body": "release confidential", "acl": {"ops": "allow"}}]})
        self.assertEqual([r["excerpt"]
                         for r in search(path, "north", "a", "release")], ["release checklist"])
        with self.assertRaises(ValueError):
            ingest(db, snapshot)
        with self.assertRaises(sqlite3.IntegrityError):
            ingest(db, {**snapshot, "revision": 2, "documents": snapshot["documents"]*2})
        self.assertEqual(search(path, "north", "a", "release")[0]["revision"], 1)
        ingest(db, {**snapshot, "revision": 2, "members": {"a": ["ops", "hold"]}})
        self.assertEqual(search(path, "north", "a", "release"), [])
        self.assertEqual(len(search(path, "south", "a", "release")), 1)
