"""Minimal MCP stdio client for Serena 2.1.0 (read-only calls). Usage as a module: with serena_session() as call: call(tool, args)."""
import asyncio, json, os, sys, time, contextlib
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

B = "C:/dev/harness-runs/serena-s0"
ENV = dict(os.environ, UV_CACHE_DIR=B + "/uv-cache", UV_PYTHON_INSTALL_DIR=B + "/python", SERENA_HOME=B + "/home", DO_NOT_TRACK="1", PYTHONUTF8="1")
ARGS = ["run", "--no-project", "--managed-python", "--python", "3.12", "--with", "serena-agent==2.1.0", "--with", "psutil", "serena", "start-mcp-server",
        "--project", B + "/cogic", "--context", "claude-code", "--mode", "no-onboarding", "--enable-web-dashboard", "false", "--open-web-dashboard", "false", "--log-level", "WARNING"]

def text_of(result):
    return "".join(getattr(c, "text", "") for c in result.content)

async def run(fn, extra=()):
    params = StdioServerParameters(command="uv", args=ARGS + list(extra), env=ENV)
    t0 = time.time()
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            t_init = time.time() - t0
            return await fn(s, t_init)
