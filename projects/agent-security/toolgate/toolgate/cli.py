import argparse
import asyncio
import json
from pathlib import Path

from .ledger import Store, initialize


def main():
    parser = argparse.ArgumentParser(description="Operator-controlled MCP stdio gateway.")
    parser.add_argument("--state", required=True)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    service = sub.add_parser("serve")
    client = sub.add_parser("call", help="Call a tool over MCP with JSON arguments on stdin.")
    for target in (service, client):
        target.add_argument("--policy", required=True)
        target.add_argument("--run", required=True)
        target.add_argument("--source", choices=("trusted", "external"), required=True)
    client.add_argument("tool")
    client.add_argument("--ticket")
    sub.add_parser("pending")
    for command in ("approve", "deny"):
        sub.add_parser(command).add_argument("ticket")
    sub.add_parser("verify").add_argument("--anchor")
    args = parser.parse_args()
    if args.cmd == "init":
        initialize(args.state)
        return
    if args.cmd == "call":
        from .client import call
        return asyncio.run(call(args))
    store = Store(args.state)
    if args.cmd == "serve":
        from .server import serve
        asyncio.run(serve(args.policy, store, args.run, args.source))
    elif args.cmd == "pending":
        print(json.dumps(store.pending(), indent=2))
    elif args.cmd == "verify":
        anchor = json.loads(Path(args.anchor).read_text()) if args.anchor else None
        print(json.dumps(store.verify(anchor)))
    else:
        store.decide(args.ticket, args.cmd == "approve")
