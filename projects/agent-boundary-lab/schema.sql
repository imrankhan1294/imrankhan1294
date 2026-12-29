PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS member (
    tenant TEXT, actor TEXT, reviewer INTEGER NOT NULL CHECK(reviewer IN (0,1)),
    PRIMARY KEY(tenant, actor)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS team_member (
    tenant TEXT, actor TEXT, team TEXT,
    PRIMARY KEY(tenant, actor, team),
    FOREIGN KEY(tenant, actor) REFERENCES member ON DELETE CASCADE
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS document (
    tenant TEXT, doc TEXT, revision INTEGER NOT NULL CHECK(revision > 0),
    body TEXT NOT NULL, embedding TEXT NOT NULL,
    PRIMARY KEY(tenant, doc)
) WITHOUT ROWID;

-- Revisions bind both the reviewed text and its ranking representation.
CREATE TRIGGER IF NOT EXISTS increasing_revision BEFORE UPDATE ON document
WHEN NEW.revision <= OLD.revision OR NEW.tenant <> OLD.tenant OR NEW.doc <> OLD.doc
BEGIN SELECT RAISE(ABORT, 'document updates require a higher revision and stable identity'); END;

CREATE TABLE IF NOT EXISTS acl (
    tenant TEXT, doc TEXT, team TEXT, effect TEXT CHECK(effect IN ('allow','deny')),
    PRIMARY KEY(tenant, doc, team),
    FOREIGN KEY(tenant, doc) REFERENCES document ON DELETE CASCADE
) WITHOUT ROWID;

CREATE INDEX IF NOT EXISTS acl_by_team ON acl(tenant, team, doc, effect);

CREATE TABLE IF NOT EXISTS run (
    id TEXT PRIMARY KEY, tenant TEXT NOT NULL, actor TEXT NOT NULL,
    cap INTEGER NOT NULL CHECK(cap > 0), used INTEGER NOT NULL DEFAULT 0 CHECK(used BETWEEN 0 AND cap),
    repeat_cap INTEGER NOT NULL CHECK(repeat_cap > 0), trip TEXT,
    FOREIGN KEY(tenant, actor) REFERENCES member
);

CREATE TABLE IF NOT EXISTS query_count (
    run_id TEXT REFERENCES run, signature TEXT, hits INTEGER NOT NULL CHECK(hits > 0),
    PRIMARY KEY(run_id, signature)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS request (
    id TEXT PRIMARY KEY, tenant TEXT NOT NULL, actor TEXT NOT NULL,
    doc TEXT NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL,
    -- Every request targets this tenant's one fixed internal review queue.
    expires INTEGER NOT NULL, approved_by TEXT,
    FOREIGN KEY(tenant, actor) REFERENCES member,
    FOREIGN KEY(tenant, doc) REFERENCES document,
    FOREIGN KEY(tenant, approved_by) REFERENCES member
);

CREATE TABLE IF NOT EXISTS outbox (
    request_id TEXT PRIMARY KEY REFERENCES request,
    tenant TEXT NOT NULL, doc TEXT NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL
);
