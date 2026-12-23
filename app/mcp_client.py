import asyncio
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.config import ServiceUnavailable, Settings

Tool = Literal["get_leave_balance", "get_employee_details", "get_workspace", "create_ticket"]


@asynccontextmanager
async def mcp_session(settings: Settings) -> AsyncIterator[ClientSession]:
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_server.server"],
        cwd=Path(__file__).resolve().parents[1],
        env={
            **{
                key: os.environ[key]
                for key in ("DB_HOST", "DB_PORT", "DB_NAME", "MCP_DB_PASSWORD")
                if key in os.environ
            },
            "DEMO_EMPLOYEE_ID": settings.employee_id,
        },
    )
    async with stdio_client(server) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        yield session


async def call_tool(settings: Settings, tool: Tool, arguments: dict[str, Any]) -> dict[str, Any]:
    if tool not in {"get_leave_balance", "get_employee_details", "get_workspace", "create_ticket"}:
        raise ServiceUnavailable("Unsupported tool.")
    try:
        async with asyncio.timeout(15), mcp_session(settings) as session:
            result = await session.call_tool(tool, arguments)
        if result.isError or result.structuredContent is None:
            raise ServiceUnavailable("The helpdesk tool could not complete the request.")
        return result.structuredContent
    except Exception as exc:
        raise ServiceUnavailable("The helpdesk tool could not complete the request.") from exc
