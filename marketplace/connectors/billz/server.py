"""Run the BILLZ connector as an MCP server so any MCP client (our runtime, Open Executive, Claude) can use it.

    BILLZ_MODE=mock python marketplace/connectors/billz/server.py            # stdio
    BILLZ_MODE=mock python marketplace/connectors/billz/server.py --http 8201

Needs the `mcp` package (Python 3.10+).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import tools  # noqa: E402

from mcp.server.fastmcp import FastMCP  # noqa: E402

mcp = FastMCP("billz")
for fn in tools.TOOLS.values():
    mcp.tool()(fn)

if __name__ == "__main__":
    if "--http" in sys.argv:
        port = int(sys.argv[sys.argv.index("--http") + 1])
        mcp.settings.port = port
        mcp.settings.host = "0.0.0.0"
        mcp.run(transport="streamable-http")
    else:
        mcp.run()
