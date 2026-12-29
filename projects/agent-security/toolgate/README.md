# Toolgate

A local MCP client connects to Toolgate over stdio. Toolgate starts the operator's upstream program, negotiates a separate MCP session using the Python SDK and forwards permitted `tools/call` requests. The operator owns the public tool descriptions and argument schemas. Only explicitly configured tools appear in discovery. Upstream resources, prompts and sampling are outside this proxy's interface.

## Operator commands

```sh
toolgate --state ./state init
toolgate --state ./state serve --policy ./gateway.json --run work-804 --source trusted
toolgate --state ./state pending
toolgate --state ./state approve TICKET
toolgate --state ./state deny TICKET
toolgate --state ./state verify > checkpoint.json
toolgate --state ./state verify --anchor checkpoint.json
```

Start the second command through your MCP host. Run the remaining commands from the operator's terminal. The upstream inherits the MCP SDK's default stdio environment and runs in the policy file's directory. Treat the upstream executable as trusted code with the operator's OS permissions.

## Review protocol

Declare a tool with `"mode":"review"` in the [policy format](../examples/gateway.json). The first valid call returns an MCP error result with `{"code":"approval_required","ticket":"…"}`. The operator inspects the exact arguments and run using `pending`, then approves or denies the ticket. For a client using the MCP Python SDK, retry the original arguments with the ticket in **request metadata**:

```python
result = await client.call_tool(
    "queue_note", {"text": "release handoff"},
    meta={"agent-toolgate/ticket": ticket},
)
```

Each gateway process reads its policy at startup. Restart active sessions to apply a policy edit. Toolgate binds the ticket to the policy content and location, run, source, tool name and canonical argument values. In a single SQLite write transaction, it claims the ticket and appends the dispatch event. Concurrent claims cannot dispatch twice. A crash or timeout after the claim can leave the upstream effect unknown. Investigate the upstream receipt before issuing another approval. For a batch host, the installed `toolgate call` client accepts JSON arguments on stdin and attaches this metadata with `--ticket TICKET`. Read and review calls use the same MCP boundary.

## Optional argument guards

A policy may require a mandatory string argument to pass one more check:

```json
{"guards":{"statement":{"type":"sqlite_select","database":"trusted-schema.db"}}}
```

Use `{"type":"stdin_argv"}` for the fixed text-command vocabulary documented in PolicyKit. The SQLite schema must come from the operator. The upstream must enforce its own database, filesystem and identity permissions at execution time.

## State and recovery

- `calls` counts admitted attempts. A first request and its approved retry each cost one unit. Set `repeats` to at least two for reviewed tools. An open breaker persists for that run across processes.
- `--source external` is a host decision for a session reading mail, web pages or other untrusted data. It excludes every reviewed action. Label every side-effecting tool `review`. Upstream implementations must honor the declared semantics.
- Audit events record decision codes, identifiers and keyed intent fingerprints. The private pending-review table contains the actual arguments so a human can inspect them. Protect and back up the state directory accordingly.
- Keep a copy of the verification checkpoint outside the state directory under a different write authority. Without a trusted checkpoint, suffix deletion is undetectable. Someone holding the signing key can forge history. The operator and gateway share a local trust boundary.
- The gateway enforces a response-size limit on decoded text and discards upstream metadata and structured output. The SDK receives the underlying frame first. This is a policy boundary for a trusted upstream process, not a transport-level memory limit.
