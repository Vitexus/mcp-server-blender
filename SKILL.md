---
name: blender
description: Drive the user's live Blender through the Blender MCP server - inspect and edit the scene, run Python, render viewport/camera images, and generate or import 3D assets, images and video.
---

# Blender MCP

Use this server when the user wants something done in Blender: modelling,
layout, materials, animation, rigging, rendering, or importing assets.

## When to use it

- The user mentions Blender, a .blend file, or a 3D scene they have open.
- The task needs the live scene: reading objects, changing them, rendering.
- An asset should be searched for and imported (Poly Haven, Sketchfab, Poly Pizza).
- A 3D model, image or video should be generated from a prompt.

## How to use it

1. Call `get_addon_status` once at the start: it reports the Blender and addon
   versions and which libraries and generators are switched on.
2. Prefer the purpose-built tools over `execute_blender_code`:
   `get_scene_info` to inspect, `look` to see, `search_assets` + `import_asset`
   to bring assets in, `generate_3d` / `generate_image` / `generate_video` for
   generated content.
3. Use `execute_blender_code` for everything else, in small steps, printing
   what you need to know. It runs arbitrary Python in the user's Blender, so
   confirm with the user before anything destructive or hard to undo.
4. After a visible change, call `look` to check the result instead of guessing.

## Configuration

- `BLENDER_HOST` / `BLENDER_PORT` - where the Blender addon listens.
- `BLENDER_MCP_READ_ONLY` - only read-only tools are registered.
- `BLENDER_MCP_SAFE_MODE` - validate scripts before they run.

The addon must be installed and its server started in Blender
(`mcp-server-blender install-addon` installs it).
