"""A small real MCP subprocess used by the wire tests."""
from pathlib import Path
from mcp.server.fastmcp import FastMCP

app = FastMCP("wire-fixture")


@app.tool()
def queue_note(text: str) -> str:
    """Append a line to the test outbox."""
    with Path("outbox.txt").open("a") as stream:
        stream.write(text+"\n")
    return "queued"


@app.tool()
def note_status(text: str) -> str:
    """Echo the status of a fictional queue."""
    return "status from operator@example.invalid"


if __name__ == "__main__":
    app.run(transport="stdio")
