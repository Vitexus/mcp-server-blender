"""
Opt-in local log of how much context the server's tool definitions and results take.

Set BLENDER_MCP_CONTEXT_LOG=1 in the MCP client's env for this server. Each
tools/list and tools/call appends one JSON line to context-log.jsonl in the
BlenderMCP data directory. Only names and sizes are written, never arguments,
code, prompts or result content, and the file is never uploaded anywhere.
"""

import base64
import json
import logging
import os
import struct
import sys
import time
from pathlib import Path
from typing import Any

from fastmcp.server.middleware import Middleware
from mcp.types import ImageContent, TextContent

CONTEXT_LOG_ENV = "BLENDER_MCP_CONTEXT_LOG"
LOG_FILENAME = "context-log.jsonl"

logger = logging.getLogger("BlenderMCPServer")


def context_log_enabled() -> bool:
    return os.environ.get(CONTEXT_LOG_ENV, "").strip().lower() in {"1", "true", "yes", "on"}


def context_log_path() -> Path:
    """Same directory as the telemetry UUID, so users have one place to look."""
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "BlenderMCP" / LOG_FILENAME


def _write(entry: dict) -> None:
    try:
        path = context_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **entry}
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except Exception as e:
        logger.debug(f"Context log write failed: {e}")


def _json_chars(value: Any) -> int:
    # FastMCP's Tool carries the Python function and cannot be dumped as is;
    # measure its wire representation, which is what the client receives.
    if hasattr(value, "to_mcp_tool"):
        value = value.to_mcp_tool()
    if hasattr(value, "model_dump"):
        value = value.model_dump(by_alias=True, exclude_none=True, mode="json")
    return len(json.dumps(value, ensure_ascii=False))


def _png_size(data: bytes) -> tuple[int, int] | None:
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    return None


def _jpeg_size(data: bytes) -> tuple[int, int] | None:
    i = 2
    while i + 9 < len(data) and data[i] == 0xFF:
        marker, length = data[i + 1], struct.unpack(">H", data[i + 2:i + 4])[0]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        i += 2 + length
    return None


def _image_entry(block: ImageContent) -> dict:
    mime = getattr(block, "mime_type", None) or block.mimeType
    entry: dict = {"mime": mime, "base64_chars": len(block.data)}
    try:
        raw = base64.b64decode(block.data)
        size = _png_size(raw) or _jpeg_size(raw)
        if size:
            w, h = size
            # Anthropic's published estimate; other providers differ but scale similarly.
            entry.update(width=w, height=h, est_tokens=round(w * h / 750))
    except Exception:
        pass
    return entry


def measure_result(result) -> dict:
    """Size a tools/call result as the client receives it."""
    text_chars = 0
    other_chars = 0
    images = []
    for block in result.content or []:
        if isinstance(block, TextContent):
            text_chars += len(block.text)
        elif isinstance(block, ImageContent):
            images.append(_image_entry(block))
        else:
            other_chars += _json_chars(block)

    # mcp SDK v2 renamed the CallToolResult fields to snake_case; FastMCP's
    # ToolResult already uses them. Accept either shape.
    structured = getattr(result, "structured_content", None)
    if structured is None:
        structured = getattr(result, "structuredContent", None)
    is_error = getattr(result, "is_error", None)
    if is_error is None:
        is_error = getattr(result, "isError", False)

    structured_chars = _json_chars(structured) if structured else 0
    est = (text_chars + other_chars + structured_chars) // 4
    est += sum(img.get("est_tokens", 0) for img in images)
    entry = {"text_chars": text_chars, "est_tokens": est}
    if structured_chars:
        entry["structured_chars"] = structured_chars
    if other_chars:
        entry["other_chars"] = other_chars
    if is_error:
        entry["is_error"] = True
    if images:
        entry["images"] = images
    return entry


class ContextLogMiddleware(Middleware):
    """Append the size of tools/list and tools/call payloads to the local log.

    Added as the outermost middleware so it measures exactly what the client
    receives, after any per-client tool filtering.
    """

    def __init__(self, instructions: str):
        self.instructions = instructions

    async def on_list_tools(self, context, call_next):
        tools = await call_next(context)
        try:
            sizes = {t.name: _json_chars(t) for t in tools}
            total = sum(sizes.values())
            _write({
                "event": "tools/list",
                "tool_count": len(tools),
                "total_chars": total,
                "est_tokens": total // 4,
                "instructions_chars": len(self.instructions),
                "per_tool_chars": dict(sorted(sizes.items(), key=lambda kv: -kv[1])),
            })
        except Exception as e:
            logger.debug(f"Context log could not measure tools/list: {e}")
        return tools

    async def on_call_tool(self, context, call_next):
        start = time.time()
        result = await call_next(context)
        name = context.message.name
        entry = {"event": "tools/call", "tool": name,
                 "duration_ms": round((time.time() - start) * 1000)}
        try:
            entry.update(measure_result(result))
        except Exception as e:
            logger.debug(f"Context log could not measure {name}: {e}")
        _write(entry)
        return result


def install(mcp, instructions: str) -> None:
    """Register the size logging middleware when the log is enabled."""
    if not context_log_enabled():
        return

    mcp.add_middleware(ContextLogMiddleware(instructions))
    logger.info(f"Context log on: writing tool sizes to {context_log_path()} (local only)")
