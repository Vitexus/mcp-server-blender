# Changelog

## 2.5.2 - 2026-12-11

Fork release synced with upstream `ahujasid/mcp-for-blender` 2.5.2
(merged 2026-12-11).

- Consolidated model-facing tool surface (17 tools) with explicit titles and
  full annotation hints (read-only, destructive, idempotent, open-world).
- New `generate_image`, `generate_video`, `generate_3d` and MCP Apps viewport
  tools; `search_assets` / `import_asset` cover Poly Haven, Sketchfab and
  Poly Pizza.
- Added `BLENDER_MCP_READ_ONLY` mode: mutating tools are not registered.
- Runs on the standalone `fastmcp` package (>= 4.1.4) with MCP SDK 2.x.
- Debian packaging: `mcprack-mcp-server-blender` companion, DEP-8 smoke test,
  `server.json` installed under `/usr/share/mcp-server-blender/`, and
  `blender-mcp` kept as a compatibility symlink.
