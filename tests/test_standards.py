"""MCP server standards: tool annotations, read-only mode and the manifest.

See mcprack/MCP-SERVER-STANDARDS.md. These tests run without Blender.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from blender_mcp import server

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
SERVER_JSON = ROOT / "server.json"

# Identity of this server kind: generated once, never changed or reused.
EXPECTED_UUID = "c3eadba0-680d-4680-8464-412eb0dcf32a"

# Every variable the server reads at runtime, with the name users set.
RUNTIME_ENV_VARS = {
    "BLENDER_HOST",
    "BLENDER_PORT",
    "BLENDERMCP_ADDONS_DIR",
    "BLENDER_USER_ADDONS",
    "BLENDER_MCP_READ_ONLY",
    "BLENDER_MCP_SAFE_MODE",
    "BLENDER_MCP_CONTEXT_LOG",
    "BLENDER_MCP_APPS",
    "BLENDER_MCP_OPENAI_FORMS",
    "BLENDER_MCP_DISABLE_TELEMETRY",
    "BLENDERMCP_NO_UPDATE_CHECK",
}


def _registered_tools() -> list:
    return list(asyncio.run(server.mcp.list_tools()))


def _manifest() -> dict:
    return json.loads(SERVER_JSON.read_text(encoding="utf-8"))


def _extension() -> dict:
    return _manifest()["_meta"]["io.modelcontextprotocol.registry/publisher-provided"][
        "cz.vitexsoftware.mcp"
    ]


def test_every_tool_has_a_title_description_and_all_annotation_hints():
    problems = []
    for tool in _registered_tools():
        mcp_tool = tool.to_mcp_tool()
        if not mcp_tool.title:
            problems.append(f"{tool.name}: no title")
        elif mcp_tool.title == tool.name:
            problems.append(f"{tool.name}: title is the function name")
        if not mcp_tool.description:
            problems.append(f"{tool.name}: no description")
        ann = mcp_tool.annotations
        if ann is None:
            problems.append(f"{tool.name}: no annotations")
            continue
        hints = (ann.read_only_hint, ann.destructive_hint, ann.idempotent_hint, ann.open_world_hint)
        if any(h is None for h in hints):
            problems.append(f"{tool.name}: not all four hints are set: {hints}")
        if ann.read_only_hint and ann.destructive_hint:
            problems.append(f"{tool.name}: read-only and destructive at once")
    assert not problems, problems


def test_tool_names_match_their_annotations():
    problems = []
    for tool in _registered_tools():
        ann = tool.to_mcp_tool().annotations
        if tool.name.startswith(("get_", "list_", "search_")) and not ann.read_only_hint:
            problems.append(f"{tool.name}: read verb but read_only_hint is not true")
        if ("delete" in tool.name or "remove" in tool.name) and not ann.destructive_hint:
            problems.append(f"{tool.name}: delete verb but destructive_hint is not true")
    assert not problems, problems


def test_read_only_mode_registers_no_mutating_tool():
    code = (
        "import asyncio, json, blender_mcp.server as s;"
        "print(json.dumps(sorted(t.name for t in asyncio.run(s.mcp.list_tools()))))"
    )
    env = {**os.environ, "BLENDER_MCP_READ_ONLY": "1", "PYTHONPATH": str(SRC)}
    out = subprocess.run(
        [sys.executable, "-c", code], env=env, cwd=ROOT, capture_output=True, text=True, check=True
    )
    names = set(json.loads(out.stdout))
    mutating = {
        "disable_telemetry", "execute_blender_code", "record_trajectory_feedback",
        "generate_3d", "generate_gaussian_world", "generate_image", "generate_video",
        "import_asset",
    }
    assert not names & mutating, names & mutating
    assert "get_scene_info" in names and "look" in names


def test_manifest_lists_the_registered_tools():
    listed = {t["name"] for t in _extension()["tools"]}
    assert listed == {t.name for t in _registered_tools()}


def test_manifest_topics_describe_the_server():
    topics = _extension()["topics"]
    assert 1 <= len(topics) <= 20
    assert len(set(topics)) == len(topics)
    assert all(t == t.lower() and " " not in t for t in topics)


def test_manifest_uuid_is_the_identity_and_does_not_drift():
    assert _extension()["uuid"] == EXPECTED_UUID


def test_manifest_lists_every_runtime_env_var():
    package = _manifest()["packages"][0]
    listed = {v["name"] for v in package["environmentVariables"]}
    assert RUNTIME_ENV_VARS <= listed, RUNTIME_ENV_VARS - listed


def test_readme_documents_every_env_var():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    missing = [name for name in RUNTIME_ENV_VARS if name not in readme]
    assert not missing, missing


def test_manifest_validates_against_the_mcprack_schema():
    mcprack_path = "/usr/lib/mcprack"
    env = {**os.environ}
    paths = [str(ROOT)]
    if Path(mcprack_path).is_dir():
        paths.append(mcprack_path)
    env["PYTHONPATH"] = os.pathsep.join(paths)
    result = subprocess.run(
        [sys.executable, "-m", "mcprack.manifest", "validate", str(SERVER_JSON)],
        env=env, cwd=ROOT, capture_output=True, text=True,
    )
    if "No module named 'mcprack'" in result.stderr:
        pytest.skip("mcprack is not installed in this environment")
    assert result.returncode == 0, result.stdout + result.stderr
