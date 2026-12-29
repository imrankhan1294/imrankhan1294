# Scope Index

Import documents, group memberships and access rules as a single versioned tenant snapshot. Query by CLI or expose one MCP tool, `search_documents(query, limit)`, to an existing agent. Each MCP process binds its tenant and actor at launch.

```sh
scope-index --db search.db ingest ../examples/tenant.json
scope-index --db search.db search --tenant workshop --actor analyst cutover
scope-index --db search.db serve --tenant workshop --actor analyst
```

Increment the tenant revision when removing a grant, changing a document or updating group membership. Reusing an older revision fails. A malformed replacement rolls back to the previous snapshot. Other tenants keep their current data.

Text search uses SQLite FTS5. User query tokens are quoted and joined with AND. Group membership and document rules build a permitted document ID relation. Explicit deny overrides matching allow rules. The ranked result query joins that relation before applying its limit. Each result carries its source document ID, a bounded excerpt and the tenant revision.

The read path opens SQLite in read-only mode for each query. Reads see a statement snapshot and may complete against the previous revision if they started before a replacement committed. Retrieval cannot retract a result already returned. Corpus-wide FTS statistics influence ranking. Use separate databases where tenants also require statistical isolation. Identity and permission to run the importer belong to the host.
