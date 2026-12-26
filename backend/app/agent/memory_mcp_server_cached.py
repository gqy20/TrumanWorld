"""Expose the current decision's read-only tools to Claude."""

from typing import Any

from mcp.server import Server
from mcp.types import TextContent, Tool

from app.agent.capabilities import DecisionTools


def create_memory_mcp_server_cached(tools: DecisionTools) -> Server:
    server = Server("trumanworld-memory-cached")

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        return tools.definitions()

    @server.call_tool(validate_input=False)
    async def call_tool(name: str, arguments: dict[str, Any]) -> list[TextContent]:
        return [TextContent(type="text", text=tools.call(name, arguments))]

    return server
