"""Replay a fictional analyst's review-queue workflow against a fresh local database."""

import json
from contextlib import closing

from controls import Identity, Refused, approve, connect, initialize, preview, propose, release, search, start_run


ANALYST = Identity("north", "analyst")
REVIEWER = Identity("north", "editor")


def seed(db):
    initialize(db)
    db.executemany("INSERT INTO member VALUES(?,?,?)",
                   [("north", "analyst", 0), ("north", "editor", 1), ("south", "analyst", 0)])
    db.executemany("INSERT INTO team_member VALUES(?,?,?)",
                   [("north", "analyst", "ops"), ("north", "editor", "ops"),
                    ("south", "analyst", "ops")])
    db.executemany("INSERT INTO document VALUES(?,?,?,?,?)", [
        ("north", "handoff", 1, "Reconcile invoice totals before switching readers.", "[3,1,0]"),
        ("north", "restricted", 1, "Synthetic finance note.", "[1,0,0]"),
        ("south", "handoff", 1, "Synthetic south tenant note.", "[1,0,0]"),
    ])
    db.executemany("INSERT INTO acl VALUES(?,?,?,?)", [
        ("north", "handoff", "ops", "allow"), ("north", "restricted", "finance", "allow"),
        ("south", "handoff", "ops", "allow"),
    ])


def decision(action, *args):
    try:
        return action(*args)
    except Refused as refusal:
        return str(refusal)


def replay(db):
    seed(db)
    run = start_run(db, ANALYST, cap=5, repeat_cap=2)
    hits = search(db, ANALYST, run, [1, 0, 0], k=1)
    ticket = propose(db, ANALYST, hits[0]["doc"])
    before = decision(release, db, ANALYST, ticket)
    snapshot = preview(db, REVIEWER, ticket)
    approve(db, REVIEWER, ticket)
    db.execute("DELETE FROM team_member WHERE tenant=? AND actor=?", ("north", "analyst"))
    revoked = decision(release, db, ANALYST, ticket)
    db.execute("INSERT INTO team_member VALUES(?,?,?)", ("north", "analyst", "ops"))
    fresh = propose(db, ANALYST, "handoff")
    approve(db, REVIEWER, fresh)
    outcomes = [release(db, ANALYST, fresh), release(db, ANALYST, fresh)]
    search(db, ANALYST, run, [1, 0, 0])
    trip = decision(search, db, ANALYST, run, [1, 0, 0])
    return {
        "retrieved": [row["doc"] for row in hits], "before_review": before,
        "reviewed_revision": snapshot["revision"], "after_revocation": revoked,
        "release_and_retry": outcomes, "outbox_rows": db.execute("SELECT count(*) FROM outbox").fetchone()[0],
        "third_identical_search": trip, "after_trip_with_new_query": decision(search, db, ANALYST, run, [0, 1, 0]),
    }


if __name__ == "__main__":
    with closing(connect(":memory:")) as database:
        print(json.dumps(replay(database), indent=2))
