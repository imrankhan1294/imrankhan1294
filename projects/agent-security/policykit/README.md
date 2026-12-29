# PolicyKit

PolicyKit provides an HTTP request path for chat clients and offline commands for CI, platform and security teams. It installs with Python's standard library as its only runtime dependency.

## Put a chat application behind the proxy

```sh
policykit proxy --port 8099 --model local-model \
  --upstream http://127.0.0.1:11434/v1/chat/completions
```

Point a non-streaming, text-only Chat Completions client to `http://127.0.0.1:8099/v1` and request the approved model. For a remote HTTPS provider use `--key-env NAME` to read its bearer token from the server environment. The proxy reconstructs messages and responses, restricts models and completion length, redacts known sensitive patterns in both directions, and refuses recognized instruction markers. Redirects, tool calls, images and streaming responses are outside the contract. The loopback socket assumes trusted local callers.

For a pipeline, `policykit content` reads text on stdin and returns cleaned text, detector counts and directive flags. Detectors cover email, US SSN-shaped strings, supported credential prefixes, bearer tokens and PEM private keys. Unicode normalization precedes matching. Ordinary text can match these patterns, and novel or semantic instructions can pass them. External-content sessions in Toolgate add a separate capability restriction.

## Gate a pull request

```sh
policykit lint tools.json --sarif > tool-schema.sarif
policykit verify-lock ./vendor ./vendor/artifacts.lock.json > integrity.json
policykit supply ./vendor > inventory.json
policykit eval > evaluation.json
policykit map integrity.json inventory.json evaluation.json > risk-evidence.json
```

`lint` accepts a JSON object with an MCP `tools` list. It checks the project's narrow scalar argument profile, wildcard scopes and duplicate names. A rejected catalog exits 1 while still writing findings. Use the SARIF output with your code-scanning system. `supply` walks a local bundle and compares scripts, skill documents, manifests and supported binaries to a reviewed lock. It flags untracked files, changed digests, selected shell/package launchers and literal credential fields in MCP configuration. A lock has the form `{"artifacts":{"SKILL.md":"<64 lowercase SHA-256 hex digits>"}}`. Review the lock under separate change control. Package trees, vendored dependencies and arbitrary binary formats require additional review.

## Identify unapproved models

```sh
policykit inventory ../examples/hosts.json < ../examples/telemetry.jsonl
policykit inventory ../examples/hosts.json --format otlp < traces.json
```

JSONL records supply an HTTPS URL and optional model. OTLP/HTTP JSON trace exports supply `server.address`, optional `server.port` and `gen_ai.request.model` on GenAI spans. Exact approved host, port and model must match. Unrecognized traffic without a model or known host is classified as unclassified. The tool emits host, model and decision, dropping URL paths and query strings. Its visibility is limited to the events your proxy or instrumentation collected.

## Verify generated output

- `policykit sql schema.db` compiles one stdin statement using SQLite EXPLAIN, a read-only connection, disabled trusted schema and a restrictive authorizer. It permits direct reads and a small function set. It never steps the underlying query. Acceptance applies to that SQLite schema and does not establish a runtime cost bound or translate to other dialects.
- `policykit argv` returns a canonical argv array for `wc -l`, `wc -c`, `sort`, `sort -u`, `uniq` or `uniq -c`. Supply input through stdin if a separate executor is authorized. The verifier never starts a shell.
- `policykit eval` replays 512 benign labeled cases across four fixture families. Supply your own JSONL with `policykit eval --corpus labels.jsonl`. Each row takes `text` and an `expected` list of detector names. The report counts unexpected and missing labels and returns the first mismatching row numbers. It omits raw input text. It does not estimate the detection rate on real attackers.

## Evidence and exit codes

The mapper associates exact input report bytes (SHA-256), pass/finding state and selected NIST AI RMF 1.0 subcategories. A mapping identifies supporting artifacts for a reviewer. It does not certify organizational compliance or authenticate the report producer. [NIST AI RMF 1.0](https://doi.org/10.6028/NIST.AI.100-1)

Exit 0 indicates acceptance, exit 1 a policy finding, and exit 2 malformed input or an unavailable resource. The argv command treats an unsupported vocabulary item as invalid input.
