"""Installed-command smoke test with synthetic tenant fixtures; no external services."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent


def invoke(command: str, *args: str, cwd: Path, payload: dict | None = None):
    executable = shutil.which(command)
    if not executable:
        raise RuntimeError(f"Activate the environment containing {command}")
    # These are fixed local executables from the activated environment, not shell commands.
    result = subprocess.run(
        [executable, *map(str, args)], cwd=cwd, check=True,
        text=True, input=json.dumps(payload) if payload is not None else "", capture_output=True,
        timeout=45,
    )
    return json.loads(result.stdout) if result.stdout.strip() else None


def verify():
    fixtures = HERE / "examples"
    if not fixtures.is_dir():
        # In a source checkout the original fixtures are one directory up.
        fixtures = HERE.parent / "examples"
    with tempfile.TemporaryDirectory(prefix="agent security ") as temp:
        root = Path(temp)
        policy_dir, work = root / "operator config", root / "client work"
        policy_dir.mkdir()
        work.mkdir()
        config = policy_dir / "gateway.json"
        snapshot = policy_dir / "tenant.json"
        shutil.copyfile(fixtures / "gateway.json", config)
        shutil.copyfile(fixtures / "tenant.json", snapshot)
        database = policy_dir / "index.db"
        state = root / "operator state"
        invoke("scope-index", "--db", database, "ingest", snapshot, cwd=work)
        invoke("toolgate", "--state", state, "init", cwd=work)

        def direct(actor):
            rows = invoke("scope-index", "--db", database, "search", "--tenant", "workshop",
                          "--actor", actor, "cutover", cwd=work)
            return sorted(row["name"] for row in rows)

        def through_gateway(run):
            result = invoke("toolgate", "--state", state, "call", "--policy", config,
                            "--run", run, "--source", "external", "search_documents",
                            cwd=work, payload={"query": "cutover"})
            if result.get("isError"):
                raise AssertionError(result)
            rows = [json.loads(item["text"]) for item in result["content"]]
            return sorted(row["name"] for row in rows)

        reviewer = direct("reviewer")
        analyst = direct("analyst")
        gateway = through_gateway("smoke-initial")
        assert reviewer == ["finance", "handoff"], reviewer
        assert analyst == gateway == ["handoff"], (analyst, gateway)

        revised = json.loads(snapshot.read_text())
        revised["revision"] += 1
        revised["members"]["analyst"] = []
        snapshot.write_text(json.dumps(revised))
        invoke("scope-index", "--db", database, "ingest", snapshot, cwd=work)
        revoked = through_gateway("smoke-revoked")
        assert revoked == [], revoked
        assert direct("reviewer") == reviewer, "Unrelated reviewer access changed"
        checkpoint = invoke("toolgate", "--state", state, "verify", cwd=work)
        assert checkpoint["seq"] > 0, checkpoint
        return {
            "reviewer_direct": reviewer, "analyst_direct": analyst,
            "analyst_via_gateway": gateway, "analyst_after_revocation": revoked,
            "ledger_verified": True,
        }


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2, sort_keys=True))
