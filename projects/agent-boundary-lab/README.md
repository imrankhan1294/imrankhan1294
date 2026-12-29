# Agent Boundary Lab

A retrieval agent wants to publish a sentence from a cutover runbook. The highest-scoring document belongs to finance. A reviewer can approve the correct runbook, but the analyst can lose access before publication. Meanwhile, retries from several workers share one run budget.

This Python and SQLite lab implements all three decisions in executable code. The demo uses a fictional dataset, hand-authored vectors and a local review queue. It runs offline with the standard library.

## Reproduce

From the root of this profile repository, using Python 3.10+ with SQLite 3.35+:

```bash
cd projects/agent-boundary-lab
python3 demo.py
python3 -m unittest -v
python3 evaluate.py
```

The demo prints the document selected, the reason for each refusal, the release receipt and the circuit breaker's decision. Each run starts fresh. The concurrency tests use independent connections to an on-disk database.

## What happens at each boundary

| Control | Enforcement point | Observable behavior |
| --- | --- | --- |
| Retrieval permissions | The SQL query resolves tenant, group membership and document rules. Any matching deny takes precedence. A materialized candidate set feeds the cosine scorer. | A test instruments the scorer and records every vector it sees. Even when forbidden documents have the best score, only the eligible vector reaches it. |
| Human approval | A request stores the requester, tenant, document, revision, text and deadline. A separate reviewer can inspect the payload. Release rechecks both parties' access, reviewer role, revision and deadline in the transaction that writes the outbox. | Removing the analyst's group after approval yields `document_unavailable`. Sixteen simultaneous releases of a valid request produce one outbox row and fifteen duplicate receipts. |
| Run circuit breaker | The host allocates a run with a total search budget and a per-query repetition limit. Workers reserve capacity in a write transaction before scoring. | With five calls available, sixteen workers receive five admissions and eleven refusals. A tripped run stays closed after reopening the database. A scoring failure consumes its reservation. |

## Retrieval experiment

Four groups each have three possible document rules (no rule, allow, deny). An analyst can belong to any subset of those groups. The experiment enumerates all **81 rule assignments × 16 membership patterns**. The fixture also includes an always-visible fallback and a second tenant reusing the same actor and document identifiers.

A separate Python set-based oracle decides which document should win. Both methods rank the same in-tenant vectors. The comparison baseline takes the first candidate and then applies the oracle's permissions. Its fixed one-slot shortlist has no remaining candidate when the winner is excluded.

| Result | Count |
| --- | ---: |
| Cases where the highest-scoring in-tenant document was eligible | 369 |
| Cases requiring the lower-scoring fallback | 927 |
| Wrong or missing top result with permissions applied before ranking | 0 / 1,296 |
| Missing top result when filtering a one-slot shortlist after ranking | 927 / 1,296 |

The 927 misses measure lost retrieval results. The baseline withheld the restricted document in each of those cases. The case proportions come from exhaustive enumeration of this small policy model. [Evaluation source](evaluate.py) · [Recorded output](results.json)

## Assumptions and limits

- The host authenticates actors, supplies tenant identity, sets budgets and exposes reviewer functions only to a trusted review UI. The demo plays both roles. A process with write access to the SQLite file is trusted.
- Search enforces the access state visible to its database statement. Revocation cannot recall text already returned to a caller. The release path performs a new check under the same write lock as the queue insertion.
- Approval binds one document revision to one tenant-local destination. External delivery requires its own idempotency and authorization decisions. The outbox test covers enqueue only.
- Repetition uses the serialized normalized vector. Different vectors can consume the remaining budget. The total cap applies per host-issued run and covers admitted searches, including ones that later fail. An already admitted search may finish after the breaker trips.
- The fixture uses exact scoring in three dimensions. Index performance, distributed policy replication, model behavior and production throughput remain unmeasured.

[Control implementation](controls.py) · [Database schema](schema.sql) · [Concurrency and regression tests](test_controls.py)
