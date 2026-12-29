"""Atomic tenant snapshots and read-only MCP retrieval over an embedded full-text index."""
import argparse
import json
import re
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS tenants(tenant TEXT PRIMARY KEY, revision INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY, tenant TEXT NOT NULL, name TEXT NOT NULL,
 body TEXT NOT NULL, UNIQUE(tenant,name));
CREATE VIRTUAL TABLE IF NOT EXISTS terms USING fts5(body, content='docs', content_rowid='id');
CREATE TRIGGER IF NOT EXISTS doc_insert AFTER INSERT ON docs BEGIN
 INSERT INTO terms(rowid,body) VALUES(new.id,new.body); END;
CREATE TRIGGER IF NOT EXISTS doc_delete AFTER DELETE ON docs BEGIN
 INSERT INTO terms(terms,rowid,body) VALUES('delete',old.id,old.body); END;
CREATE TABLE IF NOT EXISTS rules(doc INTEGER REFERENCES docs ON DELETE CASCADE,
 grp TEXT, effect TEXT CHECK(effect IN ('allow','deny')), PRIMARY KEY(doc,grp));
CREATE TABLE IF NOT EXISTS members(tenant TEXT, actor TEXT, grp TEXT, PRIMARY KEY(tenant,actor,grp));
"""
LOOKUP = """
WITH permitted AS MATERIALIZED (
 SELECT r.doc FROM members m JOIN rules r ON m.grp=r.grp
 JOIN docs d ON d.id=r.doc AND d.tenant=m.tenant
 WHERE m.tenant=? AND m.actor=? GROUP BY r.doc
 HAVING max(r.effect='allow') AND NOT max(r.effect='deny')
)
SELECT d.name, substr(d.body,1,4000) AS excerpt, t.revision
FROM terms JOIN permitted p ON p.doc=terms.rowid JOIN docs d ON d.id=p.doc
JOIN tenants t ON t.tenant=d.tenant WHERE terms MATCH ? ORDER BY rank, d.name LIMIT ?
"""


def label(s):
    if not isinstance(s, str) or not re.fullmatch(r"[\w.@-]{1,128}", s):
        raise ValueError("invalid identifier")
    return s


def ingest(db, snapshot):
    tenant, rev = label(snapshot["tenant"]), snapshot["revision"]
    if type(rev) is not int or rev < 1:
        raise ValueError("expected positive integer revision")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript(SCHEMA)
    with db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("SELECT revision FROM tenants WHERE tenant=?", (tenant,)).fetchone()
        if current and rev <= current[0]:
            raise ValueError("snapshot revision must increase")
        db.execute("INSERT OR REPLACE INTO tenants VALUES(?,?)", (tenant, rev))
        db.execute("DELETE FROM docs WHERE tenant=?", (tenant,))
        db.execute("DELETE FROM members WHERE tenant=?", (tenant,))
        for actor, groups in snapshot["members"].items():
            if not isinstance(groups, list):
                raise ValueError("expected groups array")
            db.executemany("INSERT INTO members VALUES(?,?,?)", [
                           (tenant, label(actor), label(g)) for g in groups])
        for doc in snapshot["documents"]:
            if not isinstance(doc["body"], str) or len(doc["body"].encode()) > 1024*1024:
                raise ValueError("invalid document body")
            row = db.execute("INSERT INTO docs(tenant,name,body) VALUES(?,?,?)",
                             (tenant, label(doc["id"]), doc["body"]))
            db.executemany("INSERT INTO rules VALUES(?,?,?)", [
                           (row.lastrowid, label(g), e) for g, e in doc["acl"].items()])


def search(path, tenant, actor, text, limit=5):
    if type(limit) is not int or not 1 <= limit <= 20 or len(text) > 512:
        raise ValueError("invalid query bounds")
    tokens = re.findall(r"\w+", text)
    if not tokens:
        return []
    query = " AND ".join(f'"{t}"' for t in tokens)
    db = sqlite3.connect(Path(path).resolve(strict=True).as_uri()+"?mode=ro", uri=True)
    try:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(LOOKUP, (label(tenant), label(actor), query, limit))]
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description="Tenant-scoped retrieval index.")
    parser.add_argument("--db", required=True)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ingest").add_argument("snapshot")
    for mode in ("search", "serve"):
        cmd = sub.add_parser(mode)
        cmd.add_argument("--tenant", required=True)
        cmd.add_argument("--actor", required=True)
        if mode == "search":
            cmd.add_argument("query")
    args = parser.parse_args()
    if args.cmd == "ingest":
        db = sqlite3.connect(args.db)
        try:
            ingest(db, json.loads(Path(args.snapshot).read_text()))
        finally:
            db.close()
    elif args.cmd == "search":
        print(json.dumps(search(args.db, args.tenant, args.actor, args.query)))
    else:
        from mcp.server.fastmcp import FastMCP
        service = FastMCP("scope-index")

        @service.tool()
        def search_documents(query: str, limit: int = 5) -> list[dict]:
            """Search documents the host's local principal may read."""
            return search(args.db, args.tenant, args.actor, query, limit)
        service.run(transport="stdio")
