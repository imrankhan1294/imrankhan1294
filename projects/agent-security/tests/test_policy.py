import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

from policykit.cli import coverage, sarif
from policykit.content import inspect_text
from policykit.inspection import artifact_check, endpoint, issues, shell_argv, supply, verify_sql


class Policies(unittest.TestCase):
    def test_sensitive_literal_and_unicode(self):
        row = inspect_text("owner：person＠example.invalid")
        self.assertNotIn("person", row["text"])
        self.assertEqual(row["redactions"], {"email": 1})
        self.assertEqual(inspect_text("［INST］")["flags"], ["role_marker"])

    def test_policy_corpus(self):
        result = coverage()
        self.assertEqual(result["cases"], 512)
        self.assertEqual(result["passed"], 512)

    def test_manifest_and_sarif(self):
        results = issues(
            {"tools": [{"name": "tool", "scopes": ["*"], "inputSchema": {"type": "object"}}]})
        self.assertEqual({r["rule"] for r in results}, {"open_argument_surface", "wildcard_scope"})
        self.assertEqual(sarif(results, "tools.json")["version"], "2.1.0")

    def test_shadow_endpoints(self):
        config = {"approved": {"approved.example": ["v1"]}, "known_ai_hosts": ["provider.example"]}
        for url, model, verdict in [("approved.example", "v1", "approved"), ("approved.example", "v2", "unapproved_model"),
                                    ("other.example", "v1", "unapproved_endpoint"), ("provider.example",
                                                                                     None, "unapproved_endpoint"),
                                    ("other.example", None, "unclassified"), ("approved.example:9443", "v1", "unapproved_endpoint")]:
            self.assertEqual(endpoint({"url": "https://"+url, "model": model},
                             config)["decision"], verdict)

    def test_bundle_inventory_and_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"helper.py").write_text("pass\n")
            target = root/"SKILL.md"
            target.write_text("metadata")
            lock = {"artifacts": {"SKILL.md": hashlib.sha256(target.read_bytes()).hexdigest()}}
            self.assertEqual(artifact_check(root, lock), [])
            self.assertEqual(supply(root, lock)["findings"][0]["rule"], "unlocked_artifact")
            target.write_text("changed")
            self.assertEqual(artifact_check(root, lock)[0]["rule"], "digest_mismatch")

    def test_sql_compiler_and_shell_contracts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"trusted.db"
            db = sqlite3.connect(path)
            db.execute("CREATE TABLE samples(value INTEGER)")
            db.close()
            self.assertTrue(verify_sql(path, "SELECT sum(value) FROM samples"))
            for stmt in ["DELETE FROM samples", "SELECT 1; SELECT 2", "SELECT * FROM nonexistent"]:
                self.assertFalse(verify_sql(path, stmt))
        self.assertEqual(shell_argv("wc -l"), ["wc", "-l"])
        with self.assertRaises(ValueError):
            shell_argv("wc -l file.txt")

    def test_custom_corpus_counts_false_positives_and_missed_labels(self):
        result = coverage([{"text": "example@example.invalid", "expected": []},
                           {"text": "external reference", "expected": ["bearer"]}])
        self.assertEqual(result["passed"], 0)
        self.assertEqual(result["missing_labels"], 1)
        self.assertEqual(result["unexpected_labels"], 1)
        self.assertEqual(result["first_mismatch_rows"], [1, 2])

    def test_ci_flags_unsupported_schema_keywords(self):
        tool = {"name": "lookup", "inputSchema": {"type": "object", "additionalProperties": False,
                "properties": {"q": {"type": "string", "maxLength": 20, "anyOf": []}}}}
        self.assertEqual(issues({"tools":[tool]})[0]["rule"], "unsupported_keyword:q")
