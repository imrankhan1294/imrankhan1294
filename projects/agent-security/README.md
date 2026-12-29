# Agent Security Tools

Four packages for teams running LLM applications and tool-using agents. Connect an existing MCP server, put a local chat client behind a text-filtering proxy, import your team's documents, or run compiled numeric code under a CPU deadline. Each package has its own entry point.

| Package | Interface | Use it when |
| --- | --- | --- |
| [Toolgate](toolgate/) | MCP stdio server and operator CLI | An agent needs a limited tool catalog, a reviewer for selected calls, durable call budgets and an independently checkable event history. |
| [Scope Index](scope-index/) | Snapshot importer, search CLI and MCP stdio server | Document access changes after ingestion and the agent should only retrieve results for its current tenant and principal. |
| [PolicyKit](policykit/) | HTTP proxy, CI commands, SARIF, OTLP/JSONL input | You need a check in a live request path, at pull-request time, or against exported telemetry. |
| [Wasm Task Runner](wasm-task-runner/) | Linux process CLI, JSON output | An agent produces a pure numeric WebAssembly function that should receive no host imports and run within fixed resource limits. |

## Install from a checkout

Python 3.11+ and SQLite with FTS5 are required for the Python packages. The Wasm runner uses Linux, Node 22+ and util-linux.

```sh
git clone https://github.com/imrankhan1294/imrankhan1294.git
cd imrankhan1294/projects/agent-security
python3 -m venv .venv
. .venv/bin/activate
python -m pip install ./policykit ./scope-index ./toolgate
npm install --global ./wasm-task-runner
```

The packages install from source. The build workflow also produces wheels, an npm tarball, and a clean-install verification bundle. Download **agent-security-distributions** from a successful [workflow run](https://github.com/imrankhan1294/imrankhan1294/actions/workflows/agent-security-tools.yml) (requires GitHub sign-in and expires) and follow the [installed-package quickstart](distribution/QUICKSTART.md).

## Connect an MCP host

```sh
scope-index --db examples/index.db ingest examples/tenant.json
scope-index --db examples/index.db search --tenant workshop --actor analyst cutover
toolgate --state ./operator-state init
echo '{"query":"cutover"}' | toolgate --state ./operator-state call \
  --policy examples/gateway.json --run support-01 --source external search_documents
```

In your MCP client, register the absolute path to the virtual environment's `toolgate` program with these arguments. Set the client process's `PATH` to include the virtual environment's bin directory, or replace the upstream's `command` with the absolute path to `scope-index` in the policy.

```json
{
  "mcpServers": {
    "documents": {
      "command": "/absolute/path/.venv/bin/toolgate",
      "args": ["--state", "/absolute/path/operator-state", "serve",
               "--policy", "/absolute/path/examples/gateway.json",
               "--run", "support-session-01", "--source", "external"]
    }
  }
}
```

The gateway starts its upstream in the policy file’s parent directory. If you copy the policy elsewhere, create `index.db` next to that copy or set the upstream database argument to an absolute path.

The host sets the run ID, source and upstream principal. Keep the local state directory and configuration outside the agent's file and shell capabilities. Replace the checked-in tenant snapshot with your own documents, memberships and ACLs. A new host-issued run starts a new budget.

## Verify the checkout

```sh
python -m unittest discover -s tests -v
npm --prefix wasm-task-runner test
policykit eval
policykit lint examples/gateway.json --sarif
```

The Python tests use real HTTP sockets, the MCP Python client, separate upstream and downstream processes, on-disk SQLite and parallel connections. The Node tests compile and execute Wasm binaries. CI checks the wheel installation from a separate environment outside the checkout, verifies a fictional analyst can retrieve only the permitted document, and confirms a subsequent snapshot revokes that access without changing reviewer access. [Installed-entry-point smoke test](distribution/verify_install.py) · [Verified local results](distribution/VERIFICATION.md).

## Coverage and evidence

| Control | Implementation | Inspect |
| --- | --- | --- |
| Direct prompt filtering and PII/secret redaction | PolicyKit HTTP request and response inspection | [Loopback HTTP tests](tests/test_http.py) |
| Indirect instruction defense | Host selects an external-content session. Reviewed tools disappear from discovery and explicit calls are denied. Known role/directive markers in upstream text are quarantined. | [Gateway dispatch](toolgate/toolgate/server.py) |
| Defensive regression harness | 512 labeled examples across four simple fixture families, plus cross-process enforcement tests | [Fixture generator](policykit/policykit/cli.py) |
| MCP permission proxy and human approval | Static operator catalog, typed arguments, expiring single-use approval bound to the exact intent | [MCP integration tests](tests/test_wire.py) |
| Tamper-evident audit and runaway-agent breaker | HMAC-linked events, external checkpoint validation, transactional run and repeat limits | [State and concurrency tests](tests/test_storage.py) |
| Permission-aware retrieval | Tenant revisions, atomic FTS5 imports, group grants and explicit deny precedence | [Index implementation](scope-index/scopeindex/cli.py) |
| Shadow AI inventory | Classify host and model from proxy JSONL or OTLP GenAI spans | [Inventory parser](policykit/policykit/inspection.py) |
| CI permission gate and supply-chain inventory | Lint catalogs, verify reviewed digests, inventory bundle files and inspect launcher configuration | [PolicyKit](policykit/) |
| Generated SQL and shell output verification | SQLite compile-time authorizer and a six-command stdin-only argv contract, available on gateway argument fields | [Verifier tests](tests/test_policy.py) |
| Risk evidence mapping | Associate check results and content hashes with selected NIST AI RMF subcategories | [PolicyKit reporting](policykit/) |
| Sandboxed numeric execution | Import-free Wasm in a separate Linux process with engine and OS limits | [Runner tests](wasm-task-runner/runner.test.mjs) |

## Deployment boundary

The software assumes a trusted host, kernel, database administrator, operator policy and upstream program. It runs locally and ships without an identity provider, managed secrets service, network-wide sensor or hosted control plane. The tests measure the documented interfaces. External deployments, production traffic and independent security review remain unmeasured.
