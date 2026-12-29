import sqlite3
import tempfile
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from controls import Identity, Refused, approve, connect, preview, propose, release, search, start_run
from demo import ANALYST, REVIEWER, decision, seed


class ControlsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "controls.db"
        self.db = connect(self.path)
        self.addCleanup(self.db.close)
        seed(self.db)
        self.run_id = start_run(self.db, ANALYST, cap=8, repeat_cap=3)

    def request(self):
        ticket = propose(self.db, ANALYST, "handoff")
        approve(self.db, REVIEWER, ticket)
        return ticket

    def race(self, count, call):
        ready = Barrier(count)

        def worker(_):
            with closing(connect(self.path)) as db:
                ready.wait(timeout=15)
                return call(db)

        with ThreadPoolExecutor(max_workers=count) as pool:
            return Counter(pool.map(worker, range(count)))

    def test_only_authorized_vectors_reach_scorer(self):
        scored = []
        def score(doc, query):
            scored.append(doc)
            return 1.0
        self.db.create_function("similarity", 2, score)
        hits = search(self.db, ANALYST, self.run_id, [1, 0, 0])
        self.assertEqual(scored, ["[3,1,0]"])
        self.assertEqual([(r["doc"], r["body"]) for r in hits],
                         [("handoff", "Reconcile invoice totals before switching readers.")])

    def test_tenant_and_actor_bind_run_and_request(self):
        other = Identity("south", "analyst")
        ticket = self.request()
        self.assertEqual(decision(search, self.db, other, self.run_id, [1, 0, 0]), "run_unavailable")
        self.assertEqual(decision(release, self.db, other, ticket), "request_unavailable")
        self.assertEqual(decision(release, self.db, REVIEWER, ticket), "request_unavailable")

    def test_self_review_refused_even_with_role(self):
        self.db.execute("UPDATE member SET reviewer=1 WHERE actor='analyst' AND tenant='north'")
        ticket = propose(self.db, ANALYST, "handoff")
        self.assertEqual(decision(approve, self.db, ANALYST, ticket), "independent_reviewer_required")
        self.assertEqual(decision(release, self.db, ANALYST, ticket), "approval_required")

    def test_requester_access_rechecked(self):
        ticket = self.request()
        self.db.execute("INSERT INTO team_member VALUES('north','analyst','hold')")
        self.db.execute("INSERT INTO acl VALUES('north','handoff','hold','deny')")
        self.assertEqual(decision(release, self.db, ANALYST, ticket), "document_unavailable")
        self.assertEqual(self.db.execute("SELECT count(*) FROM outbox").fetchone()[0], 0)

    def test_reviewer_role_rechecked(self):
        ticket = self.request()
        self.db.execute("UPDATE member SET reviewer=0 WHERE actor='editor'")
        self.assertEqual(decision(release, self.db, ANALYST, ticket), "independent_reviewer_required")

    def test_reviewer_access_rechecked(self):
        ticket = self.request()
        self.db.execute("DELETE FROM team_member WHERE actor='editor'")
        self.assertEqual(decision(preview, self.db, REVIEWER, ticket), "document_unavailable")
        self.assertEqual(decision(release, self.db, ANALYST, ticket), "document_unavailable")

    def test_reviewed_revision_is_immutable(self):
        ticket = self.request()
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE document SET body='Edited' WHERE doc='handoff'")
        self.db.execute("UPDATE document SET revision=revision+1 WHERE tenant='north' AND doc='handoff'")
        self.assertEqual(decision(release, self.db, ANALYST, ticket), "document_changed")

    def test_expiry_at_exact_deadline(self):
        with patch("controls.time.time", return_value=1000):
            ticket = propose(self.db, ANALYST, "handoff", ttl=2)
            approve(self.db, REVIEWER, ticket)
        with patch("controls.time.time", return_value=1002):
            self.assertEqual(decision(release, self.db, ANALYST, ticket), "approval_expired")

    def test_concurrent_release_has_one_effect(self):
        ticket = self.request()
        results = self.race(16, lambda db: release(db, ANALYST, ticket))
        self.assertEqual(results, {"queued": 1, "already_queued": 15})
        self.assertEqual(self.db.execute("SELECT count(*) FROM outbox").fetchone()[0], 1)

    def test_concurrent_budget_has_hard_ceiling(self):
        run_id = start_run(self.db, ANALYST, cap=5, repeat_cap=100)
        def attempt(db):
            try:
                search(db, ANALYST, run_id, [1, 0, 0])
                return "admitted"
            except Refused as error:
                return str(error)
        self.assertEqual(self.race(16, attempt), {"admitted": 5, "call_budget": 11})

    def test_repeat_trip_survives_restart_and_query_change(self):
        run_id = start_run(self.db, ANALYST, repeat_cap=1)
        search(self.db, ANALYST, run_id, [1, 0, 0])
        self.assertEqual(decision(search, self.db, ANALYST, run_id, [2, 0, 0]), "repeated_query")
        with closing(connect(self.path)) as reopened:
            self.assertEqual(decision(search, reopened, ANALYST, run_id, [0, 1, 0]), "repeated_query")

    def test_scoring_failure_consumes_reservation(self):
        run_id = start_run(self.db, ANALYST, cap=1)
        def unavailable(*args):
            raise RuntimeError("synthetic scoring outage")
        self.db.create_function("similarity", 2, unavailable)
        with self.assertRaises(sqlite3.OperationalError):
            search(self.db, ANALYST, run_id, [1, 0, 0])
        self.assertEqual(decision(search, self.db, ANALYST, run_id, [1, 0, 0]), "call_budget")

    def test_invalid_queries_leave_budget_intact(self):
        for q in ([0, 0, 0], [1, 2], [float("nan"), 0, 1], [True, 0, 1]):
            with self.subTest(query=q), self.assertRaises(ValueError):
                search(self.db, ANALYST, self.run_id, q)
        self.assertEqual(self.db.execute("SELECT used FROM run WHERE id=?", (self.run_id,)).fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
