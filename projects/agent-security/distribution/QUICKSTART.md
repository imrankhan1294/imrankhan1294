# Agent Security Tools: installed-package check

These artifacts are an evaluation build of the public personal portfolio source, not a production security certification. The example documents and tenants are fictional. Python 3.11+ and SQLite with FTS5 are required. The integration check runs locally without API keys or an external MCP service.

1. Download `agent-security-distributions` from a successful workflow run and extract the archive to a new directory. The GitHub Actions artifact requires a GitHub login and expires; alternatively install the packages from the public source checkout.
2. On Linux/macOS, verify all bundled file hashes (Linux `sha256sum -c SHA256SUMS`; macOS `shasum -a 256 -c SHA256SUMS`). This detects corruption, not authenticity of an untrusted download.
3. Open a terminal in the extracted bundle, create a separate environment, and install all three wheels together (Toolgate requires PolicyKit):

   ```sh
   python3 -m venv .venv
   . .venv/bin/activate
   python -m pip install -c constraints.txt ./*.whl
   python verify_install.py
   ```

   On Windows PowerShell, activate with `.\.venv\Scripts\Activate.ps1` and pass the three wheel names explicitly to pip (do not use a shell glob if your shell does not expand it).

The smoke test uses the installed `scope-index` and `toolgate` executable entry points, with the MCP gateway and upstream running in separate processes. It copies the fixture policy into a new directory that contains a space and creates `index.db` **next to the policy**, while invoking the tools from another directory. Expect this result:

```json
{
  "analyst_after_revocation": [],
  "analyst_direct": ["handoff"],
  "analyst_via_gateway": ["handoff"],
  "ledger_verified": true,
  "reviewer_direct": ["finance", "handoff"]
}
```

The reviewer is allowed to retrieve both fictional documents; the analyst may retrieve only `handoff`. The second snapshot revokes the analyst's membership, and a subsequent gateway query must return nothing while reviewer access is unchanged. The check also verifies the local gateway ledger. These are small deterministic integration cases, not a comprehensive security evaluation.

## Move the example policy safely

Toolgate starts the upstream from the policy file's parent directory. If you relocate `gateway.json`, create `index.db` in that directory, or use an absolute database path in the upstream arguments. Keep policy, state and the database outside the agent's file and shell capabilities. For concurrent live sessions, separately test your revocation and trust-boundary requirements before deployment.
