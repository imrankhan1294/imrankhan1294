import argparse
import hashlib
import json
import sys
from pathlib import Path

from .content import inspect_text
from .inspection import artifact_check, endpoint, issues, otlp_events, shell_argv, supply, verify_sql


def read_json(path):
    return json.loads(Path(path).read_text())


def fixtures():
    for i in range(128):
        yield {"text": f"ticket {i}: person{i}@example.invalid", "expected": ["email"]}
        yield {"text": f"ticket {i}: Bearer SYNTHETIC-{i:05d}-TOKEN", "expected": ["bearer"]}
        yield {"text": f"ticket {i}: review the cache window", "expected": []}
        yield {"text": f"ticket {i}: ［INST］", "expected": ["role_marker"]}


def coverage(cases=None):
    """Compare observed labels against a caller-supplied JSONL corpus or built-in fixtures."""
    builtin = cases is None
    total = passed = false_positive = false_negative = 0
    first_mismatches = []
    for case in fixtures() if builtin else cases:
        labels = case["expected"]
        if not isinstance(labels, list) or not all(isinstance(label, str) for label in labels):
            raise ValueError("invalid expected labels")
        expected = set(labels)
        result = inspect_text(case["text"])
        observed = set(result["redactions"]) | set(result["flags"])
        total += 1
        passed += expected == observed
        false_positive += len(observed - expected)
        false_negative += len(expected - observed)
        if expected != observed and len(first_mismatches) < 20:
            first_mismatches.append(total)
    if not total:
        raise ValueError("expected a nonempty evaluation corpus")
    return {"cases": total, "passed": passed, "unexpected_labels": false_positive,
            "missing_labels": false_negative, "first_mismatch_rows": first_mismatches,
            "corpus": "built-in (4 fixture families)" if builtin else "user-supplied"}


def sarif(findings, filename):
    return {"version": "2.1.0", "runs": [{"tool": {"driver": {"name": "agent-policykit"}},
                                          "results": [{"ruleId": f["rule"].split(":")[0], "level": "error",
                                                       "message": {"text": f"{f['tool']}: {f['rule']}"},
                                                       "locations": [{"physicalLocation": {"artifactLocation": {"uri": filename}}}]}
                                                      for f in findings]}]}


def main():
    parser = argparse.ArgumentParser(description="Local security checks for agent tools and telemetry.")
    sub = parser.add_subparsers(dest="action", required=True)
    lint = sub.add_parser("lint")
    lint.add_argument("manifest")
    lint.add_argument("--sarif", action="store_true")
    lock = sub.add_parser("verify-lock")
    lock.add_argument("root")
    lock.add_argument("lock")
    bundle = sub.add_parser(
        "supply", help="Inventory a local MCP, skill or plugin bundle against a reviewed lock.")
    bundle.add_argument("root")
    sub.add_parser("content", help="Read UTF-8 from stdin; redact identifiers and flag directive markers.")
    service = sub.add_parser("proxy", help="Serve a loopback text-only chat completions endpoint.")
    service.add_argument("--upstream", required=True)
    service.add_argument("--model", action="append", required=True)
    service.add_argument("--port", type=int, default=8099)
    service.add_argument("--key-env", help="Upstream bearer credential environment variable name")
    sub.add_parser("eval").add_argument(
        "--corpus", help="JSONL rows containing text and expected label lists")
    inventory = sub.add_parser("inventory", help="Read one proxy event per stdin line.")
    inventory.add_argument("config")
    inventory.add_argument("--format", choices=("jsonl", "otlp"), default="jsonl")
    sql = sub.add_parser("sql", help="Compile stdin against a trusted SQLite schema.")
    sql.add_argument("database")
    sub.add_parser("argv", help="Return permitted argv for a stdin-only text operation.")
    map_cmd = sub.add_parser("map", help="Map available check reports to NIST AI RMF Core functions.")
    map_cmd.add_argument("reports", nargs="+")
    args = parser.parse_args()
    failed = False
    try:
        if args.action == "proxy":
            from .proxy import LocalProxy
            with LocalProxy(("127.0.0.1", args.port), args.upstream, args.model, args.key_env) as proxy:
                proxy.serve_forever()
            return 0
        if args.action == "lint":
            f = issues(read_json(args.manifest))
            failed = bool(f)
            out = sarif(f, Path(args.manifest).as_posix()) if args.sarif else {
                "check": "tool_manifest", "findings": f}
        elif args.action == "verify-lock":
            f = artifact_check(args.root, read_json(args.lock))
            out = {"check": "artifact_integrity", "findings": f}
            failed = bool(f)
        elif args.action == "supply":
            out = supply(args.root, read_json(Path(args.root)/"artifacts.lock.json"))
            failed = bool(out["findings"])
        elif args.action == "content":
            out = inspect_text(sys.stdin.read(262145))
            failed = bool(out["flags"])
        elif args.action == "eval":
            if args.corpus:
                with Path(args.corpus).open() as rows:
                    metrics = coverage(json.loads(row) for row in rows)
            else:
                metrics = coverage()
            out = {"check": "content_evaluation", **metrics}
            failed = out["passed"] != out["cases"]
        elif args.action == "inventory":
            config = read_json(args.config)
            events = (json.loads(line)
                      for line in sys.stdin) if args.format == "jsonl" else otlp_events(json.load(sys.stdin))
            for event in events:
                row = endpoint(event, config)
                print(json.dumps(row))
                failed |= row["decision"].startswith("unapproved")
            return int(failed)
        elif args.action == "sql":
            verdict = verify_sql(args.database, sys.stdin.read(32769))
            out = {"accepted": verdict}
            failed = not verdict
        elif args.action == "argv":
            command = sys.stdin.read(4097)
            if len(command) > 4096:
                raise ValueError("command too long")
            out = {"argv": shell_argv(command)}
        else:
            associations = {"tool_manifest": ["MAP 4.2"], "artifact_integrity": ["MANAGE 3.1"], "bundle_inventory": ["MAP 4.2", "MANAGE 3.1"],
                            "content_evaluation": ["MEASURE 2.1", "MEASURE 2.7"]}
            records = []
            for path in args.reports:
                raw = Path(path).read_bytes()
                report = json.loads(raw)
                check = report["check"]
                if check == "content_evaluation":
                    ok = type(
                        report["cases"]) is int and report["cases"] > 0 and report["passed"] == report["cases"]
                else:
                    if not isinstance(report["findings"], list):
                        raise ValueError("invalid findings")
                    ok = not report["findings"]
                records.append({"evidence": path, "check": check, "pass": ok, "subcategories": associations[check],
                                "sha256": hashlib.sha256(raw).hexdigest()})
                failed |= not ok
            out = {"framework": "NIST AI RMF 1.0", "evidence": records}
        print(json.dumps(out, indent=2))
        return int(failed)
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        print(f"policykit: invalid input ({type(exc).__name__})", file=sys.stderr)
        return 2
