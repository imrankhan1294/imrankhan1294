"""Serialize admission, single-use approvals and keyed audit events in SQLite."""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path

from policykit.inspection import canonical

GENESIS = "0" * 64
SCHEMA = """
CREATE TABLE events(seq INTEGER PRIMARY KEY, body TEXT NOT NULL, mac TEXT NOT NULL);
CREATE TABLE budget(run TEXT PRIMARY KEY, used INTEGER NOT NULL, tripped INTEGER NOT NULL);
CREATE TABLE repeats(run TEXT, signature TEXT, hits INTEGER NOT NULL, PRIMARY KEY(run,signature));
CREATE TABLE tickets(id TEXT PRIMARY KEY, binding TEXT NOT NULL, preview TEXT NOT NULL,
 expires INTEGER NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','approved','claimed','denied')));
"""


def initialize(root):
    root = Path(root)
    root.mkdir(mode=0o700, parents=False, exist_ok=False)
    with (root/"key").open("xb") as key:
        os.chmod(key.name, 0o600)
        key.write(secrets.token_bytes(32))
    with closing(sqlite3.connect(root/"state.db")) as db:
        os.chmod(root/"state.db", 0o600)
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)


class Store:
    def __init__(self, root):
        self.root = Path(root).resolve(strict=True)
        self.key = (self.root/"key").read_bytes()
        if len(self.key) != 32:
            raise ValueError("invalid state key")

    def digest(self, domain, value):
        return hmac.new(self.key, (domain+"\n"+canonical(value)).encode(), hashlib.sha256).hexdigest()

    @contextmanager
    def transaction(self):
        uri = (self.root/"state.db").as_uri()+"?mode=rw"
        with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db:
            db.row_factory = sqlite3.Row
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db

    def event(self, db, kind, **fields):
        head = db.execute("SELECT seq,mac FROM events ORDER BY seq DESC LIMIT 1").fetchone()
        seq, prev = (head[0]+1, head[1]) if head else (1, GENESIS)
        body = {"time_ns": time.time_ns(), "kind": kind, **fields}
        tag = self.digest("event-v1", [seq, prev, body])
        db.execute("INSERT INTO events VALUES(?,?,?)", (seq, canonical(body), tag))

    def record(self, kind, **fields):
        with self.transaction() as db:
            self.event(db, kind, **fields)

    def admit(self, run, cap, repeat_cap, signature):
        with self.transaction() as db:
            db.execute("INSERT OR IGNORE INTO budget VALUES(?,0,0)", (run,))
            used, stopped = db.execute("SELECT used,tripped FROM budget WHERE run=?", (run,)).fetchone()
            if stopped:
                return False
            count = db.execute("SELECT hits FROM repeats WHERE run=? AND signature=?",
                               (run, signature)).fetchone()
            if used >= cap or (count and count[0] >= repeat_cap):
                db.execute("UPDATE budget SET tripped=1 WHERE run=?", (run,))
                self.event(db, "breaker_open", run=run, reason="budget" if used >= cap else "repeat")
                return False
            db.execute("UPDATE budget SET used=used+1 WHERE run=?", (run,))
            db.execute("""INSERT INTO repeats VALUES(?,?,1) ON CONFLICT(run,signature)
                          DO UPDATE SET hits=hits+1""", (run, signature))
            return True

    def ticket(self, binding, preview, ttl):
        with self.transaction() as db:
            old = db.execute("""SELECT id FROM tickets WHERE binding=? AND state IN ('pending','approved')
                                AND expires>? ORDER BY expires DESC LIMIT 1""", (binding, int(time.time()))).fetchone()
            if old:
                return old[0]
            token = secrets.token_urlsafe(20)
            db.execute("INSERT INTO tickets VALUES(?,?,?,?, 'pending')",
                       (token, binding, canonical(preview), int(time.time())+ttl))
            self.event(db, "review_requested", ticket=token, binding=binding)
            return token

    def pending(self):
        with self.transaction() as db:
            return [dict(r) for r in db.execute("""SELECT id,preview,expires FROM tickets WHERE state='pending'
                                                   AND expires>? ORDER BY expires,id""", (int(time.time()),))]

    def decide(self, ticket, allow):
        with self.transaction() as db:
            state = "approved" if allow else "denied"
            result = db.execute("UPDATE tickets SET state=? WHERE id=? AND state='pending' AND expires>?",
                                (state, ticket, int(time.time())))
            if result.rowcount != 1:
                raise ValueError("ticket unavailable")
            self.event(db, state, ticket=ticket)

    def begin_dispatch(self, binding, run, tool, ticket=None):
        with self.transaction() as db:
            if ticket is not None:
                changed = db.execute("""UPDATE tickets SET state='claimed' WHERE id=? AND binding=?
                                     AND state='approved' AND expires>?""", (ticket, binding, int(time.time())))
                if changed.rowcount != 1:
                    self.event(db, "claim_refused", run=run, tool=tool)
                    return False
            self.event(db, "dispatch_started", run=run, tool=tool, binding=binding, ticket=ticket)
            return True

    def verify(self, anchor=None):
        with self.transaction() as db:
            seq, prev = 0, GENESIS
            matched = anchor is None or anchor == {"seq": 0, "mac": GENESIS}
            for row in db.execute("SELECT * FROM events ORDER BY seq"):
                seq += 1
                tag = self.digest("event-v1", [seq, prev, json.loads(row["body"])])
                if seq != row["seq"] or not hmac.compare_digest(tag, row["mac"]):
                    raise ValueError(f"invalid event {seq}")
                prev = tag
                if anchor == {"seq": seq, "mac": prev}:
                    matched = True
            if not matched:
                raise ValueError("trusted checkpoint missing or mismatched")
            return {"seq": seq, "mac": prev}
