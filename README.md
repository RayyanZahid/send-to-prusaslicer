# Prusa Panel (Blender addon)

Blender 4.5+ addon that bridges Blender to PrusaSlicer.
Pick a filament, tweak layer height / infill / supports inside Blender's
sidebar, then either **slice headlessly** or **open in the PrusaSlicer GUI** —
without ever leaving your 3D viewport.

![3D Print tab in the Blender N-panel](screenshots/panel.png)

## Why

The normal Blender → print workflow is: export STL, drag into PrusaSlicer,
re-pick the same filament & settings every time, hit Slice. Every loop costs
a context switch.

This addon collapses that into two buttons:

- **Slice Now** — headless slice with overrides, G-code lands next to your STL.
- **Open in PrusaSlicer** — classic flow, for when you want to inspect the
  preview before sending.

It also tracks **what filament is loaded on your printer** so you get a
warning if you pick PLA in the dropdown while PETG is physically on the spool.

## Features

- 📋 **Material picker** — filament + print-profile dropdowns populated live
  from PrusaSlicer's own compatibility-filtered list (via
  `--query-print-filament-profiles`). No invalid combos.
- 🎚️ **Override sliders** — layer height, infill %, supports. Translated to
  PrusaSlicer CLI `--key=value` flags, applied on top of the chosen profile.
- 🧵 **Loaded-filament tracker** — offline "what's on the spool right now".
  Warning banner when your pick disagrees with what's loaded.
- ⚡ **Headless slice** — no GUI popup, G-code ready in seconds. Subprocess
  shells out; result (size, elapsed, path) reported back in the panel.
- 🪟 **GUI launch** — still one click away when you want to check the preview.
- 📤 **STL-only export** — escape hatch when you want just the file.
- 🧭 **Auto mm-scaling** — reads `scene.unit_settings.scale_length` and
  scales the STL so PrusaSlicer sees correct dimensions regardless of
  whether you model in meters or mm.

## Requirements

- **Blender 4.5** or newer (uses `bpy.ops.wm.stl_export`, Blender 4.2+)
- **PrusaSlicer 2.9+** installed locally (any vendor-bundle profile works)
- **RAYOS**\* — a small Python project that wraps the PrusaSlicer CLI with
  typed verbs. The addon shells out to
  `python path/to/rayos/main.py slicer ...`. RAYOS lives in the author's
  private repo for now — see **Standalone mode** below if you want to run
  the addon without it.

\* RAYOS is the author's personal automation platform. This addon was spun
off from that larger system; the architecture (thin Blender panel →
subprocess → typed CLI) makes the dependency swappable.

## Install

1. Download `prusa_panel.py` from this repo.
2. Blender → **Edit → Preferences → Add-ons → Install from Disk** → pick the
   `.py` file. (Or drop it into
   `%APPDATA%/Blender Foundation/Blender/4.5/scripts/addons/` directly.)
3. Toggle the filter to **Legacy** if you don't see it — single-file addons
   are filed under that category in Blender 4.2+.
4. Enable the checkbox.
5. Open the addon's preferences (click the triangle) and set:
   - **RAYOS Folder** — absolute path to your RAYOS repo (has `main.py`).
   - **Python** — interpreter that can run RAYOS (default: `python` on PATH).
   - **PrusaSlicer (GUI)** — path to `prusa-slicer.exe` for the Open button.

## Use

1. In the 3D viewport, press **N** to open the sidebar.
2. Go to the **3D Print** tab → **PrusaSlicer** panel.
3. Click **Refresh Materials** (first time only — cached after).
4. Select the mesh(es) you want to print.
5. Pick filament + print profile.
6. Optionally tick **Use override sliders** and adjust layer height / infill /
   supports.
7. Click **Slice Now** (or **Open in PrusaSlicer** for the GUI).

The panel shows the last slice result (size, elapsed time, output path).
G-code drops beside the STL in your configured export folder (or `%TEMP%`
by default).

## Architecture

```
+----------------+     subprocess      +------------------+
|  Blender UI    |  ─────────────────▶ |   RAYOS CLI      |
|  (this addon)  |                     |  main.py slicer  |
+----------------+                     +--------+---------+
        ▲                                       │
        │ STL via wm.stl_export                 │ --export-gcode
        │                                       ▼
+----------------+                     +------------------+
|  Scene mesh    |                     |  prusa-slicer-   │
|                │                     │   console.exe    │
+----------------+                     +------------------+
```

The addon itself contains **no slicing logic** — it's a UI over RAYOS's
typed `slice_model()` / `list_materials()` / `get_loaded_filament()` verbs.
That means:

- **Telemetry** (per-verb success rate, p50/p95 latency, error distribution)
  still flows into RAYOS's `data/kernel_telemetry.jsonl`.
- **Loaded-filament state** is shared between Blender, the CLI, and any
  future agents that call the verb — set it once anywhere, everyone sees it.
- **Future additions** (e.g. a `prusa_connect.upload()` verb to send G-code
  over the network once the printer is online) light up in Blender with no
  addon changes — just add a button that calls the new subcommand.

## Standalone mode (not yet implemented)

The addon is currently tightly coupled to RAYOS. A future refactor will let
it run against `prusa-slicer-console.exe` directly (no RAYOS), at the cost
of losing the loaded-filament tracker and telemetry. Contributions welcome.

## Compatibility notes

- **Binary G-code (.bgcode)**: PrusaSlicer 2.9+ produces binary G-code by
  default for MK4-family printers. The addon treats whatever extension the
  slicer writes as the truth — don't hardcode `.gcode` in downstream tools.
- **Boolean CLI flags**: PrusaSlicer's boolean config keys need
  `--key=value` joined form (not `--key value`) — the addon handles this.
- **WPA3 & printer config**: unrelated to this addon, but if you're
  bootstrapping a new MK4 on WiFi, PrusaSlicer's `prusa_printer_settings.ini`
  on a FAT32 USB is the path of least resistance.

## Development

The addon is a single `prusa_panel.py`. For a live-edit workflow,
symlink it into Blender's addons dir instead of copying:

**Windows** (needs Developer Mode or an elevated shell):

```powershell
New-Item -ItemType SymbolicLink `
  -Path "$env:APPDATA\Blender Foundation\Blender\4.5\scripts\addons\prusa_panel.py" `
  -Target "C:\path\to\blender-prusa-panel\prusa_panel.py"
```

**macOS / Linux:**

```bash
ln -sf "$PWD/prusa_panel.py" \
   ~/.config/blender/4.5/scripts/addons/prusa_panel.py
```

Then in Blender: **F3 → "Reload Scripts"** after edits, or toggle the addon
off/on in Preferences.

## License

GPL-2.0-or-later — required for Blender addons that use `bpy`.

## Author

[@RayyanZahid](https://github.com/RayyanZahid). Built in an afternoon because
ALT-TAB-ing between Blender and PrusaSlicer was shaving 30 seconds off every
print-iteration loop and it was starting to add up.

## Previous name

Originally released as `send-to-prusaslicer`. Renamed to `blender-prusa-panel`
once v2 shipped material/override support — "Send to" undersold what the
panel actually does. GitHub redirects the old URL automatically.
