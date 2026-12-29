"""MCP stdio downstream and upstream, with an operator-owned tool catalog."""
import asyncio
import hashlib
import json
import re
from contextlib import AsyncExitStack
from datetime import timedelta
from pathlib import Path

from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from policykit.content import inspect_text
from policykit.inspection import canonical, issues, shell_argv, verify_sql

META_TICKET = "agent-toolgate/ticket"


def bounded(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("invalid numeric policy limit")
    return value


def load_policy(path):
    data = json.loads(Path(path).read_text())
    for field, ceiling in (("calls", 100000), ("repeats", 100000), ("approval_ttl", 3600), ("timeout", 120)):
        bounded(data[field], 1, ceiling)
    if issues(data):
        raise ValueError("tool manifest does not meet the gateway argument contract")
    for tool in data["tools"]:
        if tool["mode"] not in ("read", "review") or not isinstance(tool["description"], str):
            raise ValueError("invalid tool contract")
        schema = tool["inputSchema"]
        # Only these schema features are supported. No reference resolution or unbounded regex work.
        if set(schema) - {"type", "properties", "additionalProperties", "required"}:
            raise ValueError("unsupported top-level schema keyword")
        for spec in schema["properties"].values():
            if set(spec) - {"type", "enum", "maxLength", "minLength", "minimum", "maximum"}:
                raise ValueError("unsupported property keyword")
        for field, guard in tool.get("guards", {}).items():
            if schema["properties"].get(field, {}).get("type") != "string" or field not in schema.get("required", []):
                raise ValueError("guard requires a mandatory string argument")
            if guard.get("type") == "sqlite_select":
                if not isinstance(guard.get("database"), str):
                    raise ValueError("guard requires a trusted SQLite database path")
            elif guard.get("type") != "stdin_argv":
                raise ValueError("unknown output guard")
        Draft202012Validator.check_schema(schema)
    return data


def reply(payload, error=False):
    return types.CallToolResult(isError=error, content=[types.TextContent(type="text", text=canonical(payload))])


def clean_result(result):
    texts = []
    size = 0
    for block in result.content:
        if not isinstance(block, types.TextContent):
            return reply({"code": "unsupported_upstream_content"}, True)
        size += len(block.text.encode())
        if size > 262144:
            return reply({"code": "response_too_large"}, True)
        item = inspect_text(block.text)
        if item["flags"]:
            return reply({"code": "upstream_content_quarantined"}, True)
        texts.append(types.TextContent(type="text", text=item["text"]))
    # Never relay upstream metadata, annotations, links or unfiltered structured payloads.
    return types.CallToolResult(isError=result.isError, content=texts)


async def serve(policy_path, store, run, source):
    policy = load_policy(policy_path)
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", run):
        raise ValueError("invalid run id")
    version = hashlib.sha256(canonical([str(Path(policy_path).resolve()), policy]).encode()).hexdigest()
    catalog = {t["name"]: t for t in policy["tools"]}
    server = Server("agent-toolgate", version="0.1.0")
    command = policy["upstream"]
    params = StdioServerParameters(command=command["command"], args=command["args"],
                                   cwd=Path(policy_path).resolve().parent)
    async with AsyncExitStack() as stack:
        reader, writer = await stack.enter_async_context(stdio_client(params))
        client = await stack.enter_async_context(ClientSession(reader, writer))
        async with asyncio.timeout(policy["timeout"]):
            await client.initialize()

        @server.list_tools()
        async def available():
            return [types.Tool(name=t["name"], description=t["description"], inputSchema=t["inputSchema"])
                    for t in catalog.values() if source == "trusted" or t["mode"] == "read"]

        @server.call_tool(validate_input=False)
        async def invoke(name, arguments):
            tool = catalog.get(name)

            def refuse(reason):
                store.record("refused", run=run, code=reason, tool=name if tool else "<unknown>")
                return reply({"code": reason}, True)
            encoded = canonical(arguments)
            size_ok = len(encoded.encode()) <= 65536
            binding = store.digest("intent-v1", [version, run, source,
                                   name, arguments]) if tool and size_ok else "invalid"
            if not store.admit(run, policy["calls"], policy["repeats"], binding):
                return reply({"code": "circuit_open"}, True)
            if not tool or (source == "external" and tool["mode"] != "read"):
                return refuse("tool_unavailable")
            if not size_ok or not Draft202012Validator(tool["inputSchema"]).is_valid(arguments):
                return refuse("argument_contract")
            for field, guard in tool.get("guards", {}).items():
                try:
                    if guard["type"] == "stdin_argv":
                        shell_argv(arguments[field])
                    elif not verify_sql(Path(policy_path).resolve().parent/guard["database"], arguments[field]):
                        return refuse("output_guard")
                except (OSError, ValueError):
                    return refuse("output_guard")
            for value in arguments.values():
                if isinstance(value, str):
                    scan = inspect_text(value)
                    if scan["redactions"] or scan["flags"]:
                        return refuse("input_content_policy")
            ticket = None
            if tool["mode"] == "review":
                context = server.request_context.meta
                meta = context.model_dump(by_alias=True) if context else {}
                ticket = meta.get(META_TICKET)
                if ticket is None:
                    token = store.ticket(binding, {"run": run, "tool": name, "args": arguments, "policy_sha256": version},
                                         policy["approval_ttl"])
                    return reply({"code": "approval_required", "ticket": token}, True)
                if not isinstance(ticket, str) or len(ticket) > 128:
                    return refuse("invalid_ticket")
            if not store.begin_dispatch(binding, run, name, ticket):
                return reply({"code": "claim_refused"}, True)
            try:
                result = await client.call_tool(name, arguments,
                                                read_timeout_seconds=timedelta(seconds=policy["timeout"]))
                response = clean_result(result)
            except Exception:
                store.record("outcome_unknown", run=run, tool=name, binding=binding)
                return reply({"code": "upstream_outcome_unknown"}, True)
            store.record("upstream_returned", run=run, tool=name, binding=binding,
                         upstream_error=result.isError, client_error=response.isError)
            return response

        inbound, outbound = await stack.enter_async_context(stdio_server())
        await server.run(inbound, outbound, server.create_initialization_options())
