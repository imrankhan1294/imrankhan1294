import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


@asynccontextmanager
async def session(config, state, run="job", source="trusted"):
    cmd = StdioServerParameters(command=shutil.which("toolgate"), args=["--state", str(state), "serve",
                                                                        "--policy", str(config), "--run", run, "--source", source])
    async with stdio_client(cmd) as (r, w), ClientSession(r, w) as client:
        await client.initialize()
        yield client


class WireTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = self.root / "policy.json"
        self.state = self.root / "state"
        self.operator("init")
        policy = json.loads((ROOT/"examples/gateway.json").read_text())
        policy["upstream"] = {"command": sys.executable, "args": [str(ROOT/"tests/upstream.py")]}
        schema = {"type": "object", "properties": {"text": {"type": "string", "maxLength": 100}},
                  "required": ["text"], "additionalProperties": False}
        policy["tools"] = [{"name": name, "description": name, "mode": mode, "inputSchema": schema}
                           for name, mode in [("queue_note", "review"), ("note_status", "read")]]
        self.config.write_text(json.dumps(policy))

    def operator(self, *args):
        return subprocess.check_output(["toolgate", "--state", str(self.state), *args], text=True)

    async def test_review_two_processes_retry_and_output_redaction(self):
        async with session(self.config, self.state) as client:
            self.assertEqual({t.name for t in (await client.list_tools()).tools}, {"queue_note", "note_status"})
            call = {"text": "check queue"}
            result = await client.call_tool("queue_note", call)
            pending = json.loads(result.content[0].text)
            self.assertEqual(pending["code"], "approval_required")
            self.assertFalse((self.root/"outbox.txt").exists())
            self.assertEqual(json.loads(self.operator("pending"))[0]["id"], pending["ticket"])
            self.operator("approve", pending["ticket"])
            meta = {"agent-toolgate/ticket": pending["ticket"]}
            wrong = await client.call_tool("queue_note", {"text": "different"}, meta=meta)
            self.assertTrue(wrong.isError)
            result = await client.call_tool("queue_note", call, meta=meta)
            self.assertFalse(result.isError)
            again = await client.call_tool("queue_note", call, meta=meta)
            self.assertTrue(again.isError)
            self.assertEqual((self.root/"outbox.txt").read_text(), "check queue\n")
            output = await client.call_tool("note_status", call)
            self.assertIn("[REDACTED:email]", output.content[0].text)
            self.assertIsNone(output.structuredContent)
            self.assertGreater(json.loads(self.operator("verify"))["seq"], 0)

    async def test_clean_room_external_session(self):
        async with session(self.config, self.state, source="external") as client:
            self.assertEqual([t.name for t in (await client.list_tools()).tools], ["note_status"])
            for tool, args in [("queue_note", {"text": "benign note"}), ("note_status", {"text": "person@example.invalid"}),
                               ("note_status", {"unknown": "field"})]:
                self.assertTrue((await client.call_tool(tool, args)).isError)
            self.assertFalse((self.root/"outbox.txt").exists())

    async def test_packaged_search_upstream(self):
        shutil.copyfile(ROOT/"examples/gateway.json", self.config)
        subprocess.run(["scope-index", "--db", str(self.root/"index.db"), "ingest",
                        str(ROOT/"examples/tenant.json")], check=True)
        async with session(self.config, self.state, source="external") as client:
            result = await client.call_tool("search_documents", {"query": "cutover"})
            self.assertFalse(result.isError)
            contents = [json.loads(row.text) for row in result.content]
            self.assertEqual([row["name"] for row in contents], ["handoff"])

    async def test_output_guard_before_dispatch_and_persistent_breaker(self):
        policy = json.loads(self.config.read_text())
        policy["tools"][1]["guards"] = {"text": {"type": "stdin_argv"}}
        policy["calls"] = 2
        self.config.write_text(json.dumps(policy))
        async with session(self.config, self.state) as client:
            rejected = await client.call_tool("note_status", {"text": "wc -l file.txt"})
            self.assertEqual(json.loads(rejected.content[0].text)["code"], "output_guard")
            accepted = await client.call_tool("note_status", {"text": "wc -l"})
            self.assertFalse(accepted.isError)
        async with session(self.config, self.state) as client:
            closed = await client.call_tool("note_status", {"text": "sort"})
            self.assertEqual(json.loads(closed.content[0].text)["code"], "circuit_open")
