# Clean-install verification (2026-12-29)

Local Linux x86-64, Python 3.12.16, MCP 1.29.0 and jsonschema 4.26.0. Built all three 0.1.0 Python wheels from source revision `db881354dc161b2b3548bafe3885aa8fd1300f30`, copied the two fictional fixtures into a standalone distribution directory, verified the SHA-256 manifest, then installed into a new virtual environment with no inherited site-packages. The verification command ran twice outside the source checkout and returned the same results both times:

| Check | Observed result |
| --- | --- |
| Reviewer direct query | `finance`, `handoff` |
| Analyst direct query | `handoff` |
| Analyst via installed Toolgate/MCP/Scope Index | `handoff` |
| Analyst after a second snapshot revokes membership | no documents |
| Reviewer after revocation | unchanged |
| Ledger verification | passed |
| `pip check` | no broken requirements |
| Existing Python unittest suite | 20 passed in 18.157 seconds |

Reproduce using [the quickstart](QUICKSTART.md) and `python verify_install.py`. The direct dependency constraints are pinned; transitive packages may resolve differently on other platforms. The upstream Pydantic settings package emits an unresolved `lifespan` annotation warning on some MCP tests; those tests still passed. No performance, production deployment, attack coverage, or independent security certification is claimed; the procedure tests just these fictional access-control and packaging cases. A failed assertion or failed command exits nonzero.
