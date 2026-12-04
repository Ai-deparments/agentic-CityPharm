"""Load connector tools for the capabilities a company installed.

transport=python     import the connector's tools.py directly (fast, used for mock mode and tests)
transport=mcp_stdio  start the connector as an MCP server process and call it over stdio   (needs `mcp`, Python 3.10+)
transport=mcp_http   call a running MCP server over streamable HTTP                         (needs `mcp`, Python 3.10+)
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ..catalog import DEFAULT_MARKETPLACE


class ConnectorError(RuntimeError):
    pass


class Tools(dict):
    """A python connector's TOOLS, with the module they come from (`module`): `agentco check` asks it for its own check
    hooks (bind, check_sample, probe). Everything else uses it as the plain dict it is."""
    module: Any = None


def load_python_tools(connector_id: str, entry: str, mode: str, marketplace: Path = DEFAULT_MARKETPLACE,
                      base: Optional[Path] = None, config: Optional[Dict[str, Any]] = None, store: Any = None,
                      company_dir: Optional[Path] = None) -> Dict[str, Callable[..., Any]]:
    """The connector's TOOLS. It reads <ID>_MODE and <ID>_CONFIG (JSON: the settings of the package it comes with, as
    the company set them) when it is imported: each capability gets its own copy, made with its own mode.
    `store`: when the module defines bind(store, company_dir), it is called with the company's database and folder, so
    the connector answers from the company's own tables — its package's (a connector that comes with a package), or
    the platform's (`registry`: the staff list). A vendor's connector defines no bind: it talks to its own API."""
    path = Path(base or marketplace) / "connectors" / connector_id / (entry or "tools.py")
    if not path.exists():
        raise ConnectorError(f"Connector '{connector_id}' has no {path.name}")
    prefix = connector_id.upper().replace('-', '_')
    os.environ[f"{prefix}_MODE"] = mode
    os.environ[f"{prefix}_CONFIG"] = json.dumps(config or {}, ensure_ascii=False)
    spec = importlib.util.spec_from_file_location(f"connector_{connector_id.replace('-', '_')}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    if store is not None and callable(getattr(module, "bind", None)):
        module.bind(store, company_dir)
    tools = Tools(getattr(module, "TOOLS"))
    tools.module = module
    return tools


class MCPTools:
    """Call tools on an MCP server. One short session per call keeps this simple and robust."""

    def __init__(self, transport: str, entry: str, env: Dict[str, str], headers: Optional[Dict[str, str]] = None):
        self.transport, self.entry, self.env, self.headers = transport, entry, env, headers or {}

    async def _call(self, name: str, args: Dict[str, Any]) -> Any:
        try:
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
            from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
        except ImportError as exc:  # pragma: no cover - depends on the deployment image
            raise ConnectorError("MCP connectors need the `mcp` package (Python 3.10+)") from exc
        if self.transport == "mcp_http":                  # mcp 2: the HTTP client carries the headers (a sign-in token)
            async with create_mcp_http_client(headers=self.headers) as http, \
                    streamable_http_client(self.entry, http_client=http) as (read, write):
                async with ClientSession(read, write) as s:
                    await s.initialize()
                    res = await s.call_tool(name, args)
        else:
            cmd, *argv = self.entry.split()
            async with stdio_client(StdioServerParameters(command=cmd, args=argv, env={**os.environ, **self.env})) as (read, write):
                async with ClientSession(read, write) as s:
                    await s.initialize()
                    res = await s.call_tool(name, args)
        return "\n".join(getattr(c, "text", "") for c in res.content)

    def tool(self, name: str) -> Callable[..., Any]:
        return lambda **kwargs: asyncio.run(self._call(name, kwargs))


def load_tools(connector: Dict[str, Any], marketplace: Path = DEFAULT_MARKETPLACE,
               package_search: Optional[List[Path]] = None, config: Optional[Dict[str, Any]] = None, store: Any = None,
               company_dir: Optional[Path] = None) -> Dict[str, Callable[..., Any]]:
    """connector = one entry of plan.connectors (resolved). A connector shipped by a package is found in that package,
    `config` is that package's settings, and `store` / `company_dir` reach its bind(), if it has one (load_python_tools)."""
    if connector["mode"] == "off":
        return {}
    if connector["transport"] == "python":
        base = None
        if connector.get("package"):
            dirs = package_search or [Path(marketplace) / "packages"]
            base = next((Path(d) / connector["package"] for d in dirs if (Path(d) / connector["package"]).is_dir()), None)
            if base is None:
                raise ConnectorError(f"package '{connector['package']}' of connector '{connector['connector']}' not found")
        return load_python_tools(connector["connector"], connector["entry"], connector["mode"], marketplace, base, config,
                                 store, company_dir)
    client = MCPTools(connector["transport"], connector["entry"], {"MODE": connector["mode"]})
    return {t["name"]: client.tool(t["name"]) for t in connector["tools"]}
