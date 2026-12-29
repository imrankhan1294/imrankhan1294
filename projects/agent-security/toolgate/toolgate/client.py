"""One-shot MCP client for operators and batch hosts."""
import json
import shutil
import sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def call(args):
    gateway = shutil.which("toolgate")
    if not gateway:
        raise ValueError("install toolgate and activate its virtual environment")
    target = StdioServerParameters(command=gateway, args=[
        "--state", str(Path(args.state).resolve()), "serve",
        "--policy", str(Path(args.policy).resolve()), "--run", args.run, "--source", args.source])
    payload = json.load(sys.stdin)
    if not isinstance(payload, dict):
        raise ValueError("stdin must contain a JSON arguments object")
    async with stdio_client(target) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        meta = {"agent-toolgate/ticket": args.ticket} if args.ticket else None
        result = await session.call_tool(args.tool, payload, meta=meta)
        print(result.model_dump_json(by_alias=True, exclude_none=True))
        return int(result.isError)
