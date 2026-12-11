"""Tests for the opt-in local context-size log."""

from __future__ import annotations

import asyncio
import base64
import json
import struct
import zlib

import pytest
from fastmcp import FastMCP
from fastmcp.server.middleware import Middleware
from mcp.types import CallToolResult, ImageContent, TextContent

from blender_mcp import context_log


def _png(w: int, h: int) -> bytes:
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b"")


@pytest.fixture
def log_path(tmp_path, monkeypatch):
    path = tmp_path / "context-log.jsonl"
    monkeypatch.setattr(context_log, "context_log_path", lambda: path)
    return path


def _server() -> FastMCP:
    mcp = FastMCP("test")

    @mcp.tool()
    def echo(text: str) -> str:
        """Echo text back."""
        return text

    @mcp.tool()
    def snap() -> list:
        """Return an image."""
        data = base64.b64encode(_png(750, 400)).decode()
        return [ImageContent(type="image", data=data, mimeType="image/png"),
                TextContent(type="text", text="caption")]

    return mcp


def _list(mcp: FastMCP):
    return asyncio.run(mcp.list_tools())


def _call(mcp: FastMCP, name: str, arguments: dict):
    return asyncio.run(mcp.call_tool(name, arguments))


def _entries(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_disabled_by_default(log_path, monkeypatch):
    monkeypatch.delenv(context_log.CONTEXT_LOG_ENV, raising=False)
    mcp = _server()
    context_log.install(mcp, "instructions")
    _list(mcp)
    assert not log_path.exists()


def test_logs_sizes_not_content(log_path, monkeypatch):
    monkeypatch.setenv(context_log.CONTEXT_LOG_ENV, "1")
    mcp = _server()
    context_log.install(mcp, "x" * 40)

    _list(mcp)
    secret = "do-not-log-me " * 10
    _call(mcp, "echo", {"text": secret})
    _call(mcp, "snap", {})

    listed, echoed, snapped = _entries(log_path)
    assert listed["event"] == "tools/list"
    assert listed["tool_count"] == 2
    assert listed["instructions_chars"] == 40
    assert set(listed["per_tool_chars"]) == {"echo", "snap"}

    assert echoed["tool"] == "echo"
    assert echoed["text_chars"] == len(secret)
    assert "do-not-log-me" not in log_path.read_text()

    assert snapped["images"][0]["width"] == 750
    assert snapped["images"][0]["height"] == 400
    assert snapped["images"][0]["est_tokens"] == 400
    assert snapped["est_tokens"] == 400 + len("caption") // 4


def test_keeps_existing_tools_list_filter(log_path, monkeypatch):
    monkeypatch.setenv(context_log.CONTEXT_LOG_ENV, "1")
    mcp = _server()

    class _OnlyEcho(Middleware):
        async def on_list_tools(self, context, call_next):
            return [t for t in await call_next(context) if t.name == "echo"]

    # Installed first, so it is the outermost middleware and logs exactly
    # what the client receives after the filter.
    context_log.install(mcp, "")
    mcp.add_middleware(_OnlyEcho())
    response = _list(mcp)

    assert [t.name for t in response] == ["echo"]
    assert list(_entries(log_path)[0]["per_tool_chars"]) == ["echo"]
