"""Reference controls for an embedded agent host. Identity comes from the trusted caller."""

import json
import math
import sqlite3
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path


class Refused(Exception):
    """A policy decision with a stable, content-free reason code."""


@dataclass(frozen=True)
class Identity:
    tenant: str
    actor: str


def vector(values):
    if not isinstance(values, (list, tuple)) or len(values) != 3:
        raise ValueError("expected a three-dimensional vector")
    if any(type(v) not in (int, float) or abs(v) > 1e12 or not math.isfinite(v) for v in values):
        raise ValueError("invalid vector component")
    length = math.hypot(*values)
    if length == 0:
        raise ValueError("zero vector")
    return [v / length if v else 0.0 for v in values]


def similarity(left, right):
    return sum(a * b for a, b in zip(vector(json.loads(left)), json.loads(right), strict=True))


def connect(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.create_function("similarity", 2, similarity, deterministic=True)
    return db


def initialize(db):
    db.executescript(Path(__file__).with_name("schema.sql").read_text())


@contextmanager
def writer(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


# Parameters are always tenant, actor. Both ranking and release use this relation.
VISIBLE = """
    SELECT d.* FROM document d
    WHERE d.tenant = :tenant AND d.doc IN (
        SELECT a.doc FROM team_member m
        JOIN acl a ON a.tenant = m.tenant AND a.team = m.team
        WHERE m.tenant = :tenant AND m.actor = :actor
        GROUP BY a.doc
        HAVING MAX(a.effect = 'allow') = 1 AND MAX(a.effect = 'deny') = 0
    )
"""


def params(who):
    return {"tenant": who.tenant, "actor": who.actor}


def visible_doc(db, who, doc):
    row = db.execute(VISIBLE + " AND d.doc = :doc", {**params(who), "doc": doc}).fetchone()
    if row is None:
        raise Refused("document_unavailable")
    return row


def start_run(db, who, cap=20, repeat_cap=3):
    if any(type(n) is not int or not 1 <= n <= 10000 for n in (cap, repeat_cap)):
        raise ValueError("budgets must be integers from 1 through 10000")
    run_id = uuid.uuid4().hex
    db.execute("INSERT INTO run(id,tenant,actor,cap,repeat_cap) VALUES(?,?,?,?,?)",
               (run_id, who.tenant, who.actor, cap, repeat_cap))
    return run_id


def search(db, who, run_id, query, k=3):
    if type(k) is not int or not 1 <= k <= 50:
        raise ValueError("k must be between 1 and 50")
    signature = json.dumps(vector(query), separators=(",", ":"))
    bindings = {**params(who), "run": run_id, "query": signature, "k": k}
    # The admission decision survives a later scoring error or worker crash.
    with writer(db):
        run = db.execute("SELECT * FROM run WHERE id=:run AND tenant=:tenant AND actor=:actor",
                         bindings).fetchone()
        if run is None:
            raise Refused("run_unavailable")
        reason = run["trip"]
        if not reason:
            count = db.execute("SELECT hits FROM query_count WHERE run_id=:run AND signature=:query",
                               bindings).fetchone()
            if run["used"] >= run["cap"]:
                reason = "call_budget"
            elif count and count["hits"] >= run["repeat_cap"]:
                reason = "repeated_query"
            if reason:
                db.execute("UPDATE run SET trip=? WHERE id=?", (reason, run_id))
            else:
                db.execute("UPDATE run SET used=used+1 WHERE id=?", (run_id,))
                db.execute("""INSERT INTO query_count VALUES(:run,:query,1)
                              ON CONFLICT(run_id, signature) DO UPDATE SET hits=hits+1""", bindings)
    if reason:
        raise Refused(reason)
    sql = f"""WITH candidates AS MATERIALIZED ({VISIBLE})
              SELECT doc, revision, body, similarity(embedding, :query) AS score
              FROM candidates ORDER BY score DESC, doc LIMIT :k"""
    return [dict(row) for row in db.execute(sql, bindings)]


def propose(db, who, doc, ttl=300):
    if type(ttl) is not int or not 1 <= ttl <= 3600:
        raise ValueError("approval lifetime must be 1 through 3600 seconds")
    with writer(db):
        row = visible_doc(db, who, doc)
        request_id = uuid.uuid4().hex
        db.execute("""INSERT INTO request(id,tenant,actor,doc,revision,body,expires)
                      VALUES(?,?,?,?,?,?,?)""", (request_id, who.tenant, who.actor, doc,
                      row["revision"], row["body"], int(time.time()) + ttl))
    return request_id


def lookup(db, who, request_id):
    row = db.execute("SELECT * FROM request WHERE id=? AND tenant=?",
                     (request_id, who.tenant)).fetchone()
    if row is None:
        raise Refused("request_unavailable")
    return row


def check_current(db, who, request):
    if request["expires"] <= int(time.time()):
        raise Refused("approval_expired")
    current = visible_doc(db, who, request["doc"])
    if (current["revision"], current["body"]) != (request["revision"], request["body"]):
        raise Refused("document_changed")


def review(db, who, request):
    role = db.execute("SELECT reviewer FROM member WHERE tenant=? AND actor=?",
                      (who.tenant, who.actor)).fetchone()
    if not role or not role[0] or who.actor == request["actor"]:
        raise Refused("independent_reviewer_required")
    check_current(db, who, request)


def preview(db, who, request_id):
    """Trusted review UI can display the immutable payload and fixed destination."""
    with writer(db):
        request = lookup(db, who, request_id)
        review(db, who, request)
        return {key: request[key] for key in ("id", "tenant", "actor", "doc", "revision", "body", "expires")}


def approve(db, who, request_id):
    with writer(db):
        request = lookup(db, who, request_id)
        review(db, who, request)
        check_current(db, Identity(who.tenant, request["actor"]), request)
        if request["approved_by"] and request["approved_by"] != who.actor:
            raise Refused("already_reviewed")
        db.execute("UPDATE request SET approved_by=? WHERE id=?", (who.actor, request_id))


def release(db, who, request_id):
    """Append to a tenant-local outbox. No external transport or credentials."""
    with writer(db):
        request = lookup(db, who, request_id)
        if request["actor"] != who.actor:
            raise Refused("request_unavailable")
        if db.execute("SELECT 1 FROM outbox WHERE request_id=?", (request_id,)).fetchone():
            return "already_queued"
        if not request["approved_by"]:
            raise Refused("approval_required")
        check_current(db, who, request)
        review(db, Identity(who.tenant, request["approved_by"]), request)
        db.execute("INSERT INTO outbox VALUES(?,?,?,?,?)", (request_id, who.tenant,
                   request["doc"], request["revision"], request["body"]))
    return "queued"
