# -*- coding: utf-8 -*-
"""
MCP Client Manager.

Manages connections to MCP servers (Weather, Carbon) and provides
their tools as LangChain-compatible tools for the agent.

Uses langchain-mcp-adapters to bridge MCP tools → LangChain tools.
Servers run as subprocesses with stdio transport.
"""

import sys
from pathlib import Path
from contextlib import asynccontextmanager

from langchain_mcp_adapters.tools import load_mcp_tools
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


MCP_SERVERS_DIR = Path(__file__).parent.parent / "mcp_servers"

# Server configurations
WEATHER_SERVER = StdioServerParameters(
    command=sys.executable,
    args=[str(MCP_SERVERS_DIR / "weather" / "server.py")],
)

CARBON_SERVER = StdioServerParameters(
    command=sys.executable,
    args=[str(MCP_SERVERS_DIR / "carbon" / "server.py")],
)


@asynccontextmanager
async def get_weather_tools():
    """Connect to Weather MCP server and yield LangChain tools."""
    async with stdio_client(WEATHER_SERVER) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await load_mcp_tools(session)
            yield tools


@asynccontextmanager
async def get_carbon_tools():
    """Connect to Carbon Intensity MCP server and yield LangChain tools."""
    async with stdio_client(CARBON_SERVER) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await load_mcp_tools(session)
            yield tools


@asynccontextmanager
async def get_all_mcp_tools():
    """Connect to all MCP servers and yield combined LangChain tools."""
    async with stdio_client(WEATHER_SERVER) as (w_read, w_write):
        async with ClientSession(w_read, w_write) as weather_session:
            await weather_session.initialize()
            weather_tools = await load_mcp_tools(weather_session)

            async with stdio_client(CARBON_SERVER) as (c_read, c_write):
                async with ClientSession(c_read, c_write) as carbon_session:
                    await carbon_session.initialize()
                    carbon_tools = await load_mcp_tools(carbon_session)

                    yield weather_tools + carbon_tools
