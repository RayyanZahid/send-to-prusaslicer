bl_info = {
    "name": "Send to PrusaSlicer",
    "author": "Rayyan",
    "version": (2, 0, 0),
    "blender": (4, 5, 0),
    "location": "View3D > Sidebar > 3D Print",
    "description": "Material picker, override sliders, headless slicing via RAYOS CLI",
    "category": "Import-Export",
}

import bpy
import os
import json
import subprocess
import tempfile
import re
from bpy.types import Panel, Operator, AddonPreferences, PropertyGroup
from bpy.props import (
    StringProperty, BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty,
)


DEFAULT_RAYOS_DIR = r"C:\Users\jtole\Documents\2026\life"
DEFAULT_PYTHON = "python"
DEFAULT_SLICER = r"C:\Program Files\Prusa3D\PrusaSlicer\prusa-slicer.exe"

# Windows: suppress console flash when shelling out from Blender.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Module-level holders so EnumProperty items don't get GC'd by Python while
# Blender is still rendering the dropdown (a known Blender footgun).
_FILAMENT_ITEMS = [("__none__", "(refresh materials)", "")]
_PRINT_ITEMS = [("__none__", "(refresh materials)", "")]
_MATERIALS_CACHE = {"printer": None, "loaded": None, "data": None}


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------


def _safe_name(name):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "blender_export"


def _prefs(context):
    return context.preferences.addons[__name__].preferences


def _settings(context):
    return context.scene.send_to_prusa


def _selected_meshes(context):
    return [o for o in context.view_layer.objects if o.type == 'MESH' and o.select_get()]


def _compute_scale(context, prefs):
    if prefs.auto_scale_to_mm:
        return context.scene.unit_settings.scale_length * 1000.0
    return 1.0


def _export_path(prefs, name):
    base = bpy.path.abspath(prefs.export_dir) if prefs.export_dir else tempfile.gettempdir()
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, f"{_safe_name(name)}.stl")


def _gcode_path(stl_path):
    base, _ = os.path.splitext(stl_path)
    return base + ".gcode"


def _export_stl(filepath, scale):
    bpy.ops.wm.stl_export(
        filepath=filepath,
        export_selected_objects=True,
        global_scale=scale,
        forward_axis='Y',
        up_axis='Z',
        apply_modifiers=True,
    )


def _run_rayos(prefs, args, timeout_s=600):
    """Shell out to RAYOS CLI. Returns (returncode, stdout, stderr)."""
    cmd = [prefs.python_exe, "main.py", "slicer"] + list(args)
    try:
        proc = subprocess.run(
            cmd,
            cwd=bpy.path.abspath(prefs.rayos_dir),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            creationflags=_NO_WINDOW,
        )
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except FileNotFoundError as e:
        return 127, "", f"could not run python: {e}"
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout after {timeout_s}s"
    except Exception as e:
        return 1, "", f"{type(e).__name__}: {e}"


# ---------------------------------------------------------------------------
# Materials cache + dynamic enum items
# ---------------------------------------------------------------------------


def refresh_materials(context, prefs):
    """Pull material/print catalog + loaded-filament from RAYOS. Mutates module
    cache + EnumProperty item lists. Returns (ok: bool, message: str)."""
    global _FILAMENT_ITEMS, _PRINT_ITEMS, _MATERIALS_CACHE

    rc, out, err = _run_rayos(prefs, ["materials", "--json"], timeout_s=30)
    if rc != 0:
        return False, (err or out or "materials query failed").strip().splitlines()[-1]
    try:
        data = json.loads(out)
    except json.JSONDecodeError as e:
        return False, f"bad JSON from slicer materials: {e}"

    _MATERIALS_CACHE["printer"] = data.get("printer")
    _MATERIALS_CACHE["loaded"] = data.get("loaded_filament")
    _MATERIALS_CACHE["data"] = data

    fils = data.get("all_filaments") or []
    _FILAMENT_ITEMS = [(f, f, "") for f in fils] or [("__none__", "(none)", "")]

    prints = data.get("print_profiles") or []
    _PRINT_ITEMS = [(p["name"], p["name"], "") for p in prints if p.get("name")] \
                   or [("__none__", "(none)", "")]

    return True, f"{len(fils)} filament(s), {len(prints)} print profile(s)"


def _filament_items_cb(self, context):
    return _FILAMENT_ITEMS


def _print_items_cb(self, context):
    return _PRINT_ITEMS


# ---------------------------------------------------------------------------
# Property group on Scene
# ---------------------------------------------------------------------------


class SendToPrusaSettings(PropertyGroup):
    filament: EnumProperty(
        name="Filament",
        items=_filament_items_cb,
        description="Material profile (Refresh to pull live list from RAYOS)",
    )
    print_profile: EnumProperty(
        name="Print Profile",
        items=_print_items_cb,
        description="Print profile (layer height + speed strategy)",
    )
    use_overrides: BoolProperty(
        name="Use override sliders",
        default=False,
        description="If off, the print profile decides layer height / infill / supports",
    )
    layer_height: FloatProperty(
        name="Layer Height (mm)", default=0.20, min=0.05, max=0.40, step=1, precision=2,
    )
    fill_density: IntProperty(
        name="Infill (%)", default=15, min=0, max=100, subtype='PERCENTAGE',
    )
    supports: BoolProperty(name="Generate Supports", default=False)
    last_status: StringProperty(default="")


# ---------------------------------------------------------------------------
# Preferences
# ---------------------------------------------------------------------------


class PrusaSlicerPrefs(AddonPreferences):
    bl_idname = __name__

    rayos_dir: StringProperty(
        name="RAYOS Folder",
        subtype='DIR_PATH',
        default=DEFAULT_RAYOS_DIR,
        description="Path to the life/ project containing main.py",
    )
    python_exe: StringProperty(
        name="Python",
        default=DEFAULT_PYTHON,
        description="Python interpreter used to run RAYOS (must have RAYOS deps installed)",
    )
    slicer_path: StringProperty(
        name="PrusaSlicer (GUI)",
        subtype='FILE_PATH',
        default=DEFAULT_SLICER,
        description="GUI binary used by 'Open in PrusaSlicer'",
    )
    export_dir: StringProperty(
        name="Export Folder",
        subtype='DIR_PATH',
        default="",
        description="Where exported STLs (and resulting G-code) go. Empty = system temp.",
    )
    auto_scale_to_mm: BoolProperty(name="Auto-scale to mm from scene units", default=True)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "rayos_dir")
        layout.prop(self, "python_exe")
        layout.prop(self, "slicer_path")
        layout.prop(self, "export_dir")
        layout.prop(self, "auto_scale_to_mm")


# ---------------------------------------------------------------------------
# Operators
# ---------------------------------------------------------------------------


class SEND_TO_PRUSA_OT_refresh(Operator):
    bl_idname = "send_to_prusa.refresh"
    bl_label = "Refresh Materials"
    bl_description = "Pull material/print profile catalog from RAYOS slicer materials"

    def execute(self, context):
        prefs = _prefs(context)
        ok, msg = refresh_materials(context, prefs)
        if not ok:
            self.report({'ERROR'}, msg)
            return {'CANCELLED'}
        self.report({'INFO'}, msg)
        return {'FINISHED'}


class SEND_TO_PRUSA_OT_set_loaded(Operator):
    bl_idname = "send_to_prusa.set_loaded"
    bl_label = "Mark Loaded"
    bl_description = "Tell RAYOS that the currently picked filament is what's on the spool"

    def execute(self, context):
        prefs = _prefs(context)
        s = _settings(context)
        if not s.filament or s.filament == "__none__":
            self.report({'ERROR'}, "Pick a filament first")
            return {'CANCELLED'}
        rc, out, err = _run_rayos(prefs, ["loaded", s.filament], timeout_s=30)
        if rc != 0:
            self.report({'ERROR'}, (err or out).strip().splitlines()[-1] if (err or out) else "set failed")
            return {'CANCELLED'}
        # Update cache so the panel re-renders without warning.
        _MATERIALS_CACHE["loaded"] = s.filament
        self.report({'INFO'}, f"loaded = {s.filament}")
        return {'FINISHED'}


class SEND_TO_PRUSA_OT_slice(Operator):
    bl_idname = "send_to_prusa.slice"
    bl_label = "Slice Now"
    bl_description = "Export selection to STL and slice headlessly via RAYOS"

    @classmethod
    def poll(cls, context):
        return bool(_selected_meshes(context))

    def execute(self, context):
        prefs = _prefs(context)
        s = _settings(context)

        active = context.active_object
        base = active.name if active and active.type == 'MESH' else "selection"
        stl_path = _export_path(prefs, base)
        gcode_path = _gcode_path(stl_path)
        scale = _compute_scale(context, prefs)

        try:
            _export_stl(stl_path, scale)
        except Exception as e:
            s.last_status = f"export failed: {e}"
            self.report({'ERROR'}, s.last_status)
            return {'CANCELLED'}

        args = ["slice", stl_path, "-o", gcode_path, "--json"]
        if s.filament and s.filament != "__none__":
            args += ["--filament", s.filament]
        if s.print_profile and s.print_profile != "__none__":
            args += ["--print-profile", s.print_profile]
        if s.use_overrides:
            args += ["--set", f"layer_height={s.layer_height:.2f}"]
            args += ["--set", f"fill_density={s.fill_density}%"]
            args += ["--set", f"support_material={1 if s.supports else 0}"]

        rc, out, err = _run_rayos(prefs, args, timeout_s=900)
        if rc != 0 and not out.strip().startswith("{"):
            s.last_status = (err or out).strip().splitlines()[-1] if (err or out) else f"slice exit {rc}"
            self.report({'ERROR'}, s.last_status)
            return {'CANCELLED'}

        try:
            result = json.loads(out)
        except json.JSONDecodeError:
            s.last_status = "slicer returned non-JSON output"
            self.report({'ERROR'}, s.last_status)
            return {'CANCELLED'}

        if not result.get("ok"):
            kind = result.get("error_kind") or "error"
            err_msg = (result.get("error") or "slice failed").splitlines()[0]
            s.last_status = f"{kind}: {err_msg}"
            self.report({'ERROR'}, s.last_status)
            return {'CANCELLED'}

        size_kb = result.get("output_size_bytes", 0) / 1024.0
        s.last_status = f"{size_kb:.1f} KB / {result.get('elapsed_s')}s -> {os.path.basename(result.get('output_path') or '')}"
        self.report({'INFO'}, f"Sliced: {s.last_status}")
        return {'FINISHED'}


class SEND_TO_PRUSA_OT_open_gui(Operator):
    bl_idname = "send_to_prusa.open_gui"
    bl_label = "Open in PrusaSlicer"
    bl_description = "Export selection to STL and open in PrusaSlicer GUI"

    @classmethod
    def poll(cls, context):
        return bool(_selected_meshes(context))

    def execute(self, context):
        prefs = _prefs(context)
        if not os.path.isfile(prefs.slicer_path):
            self.report({'ERROR'}, f"PrusaSlicer not found: {prefs.slicer_path}")
            return {'CANCELLED'}

        active = context.active_object
        base = active.name if active and active.type == 'MESH' else "selection"
        stl_path = _export_path(prefs, base)
        scale = _compute_scale(context, prefs)
        try:
            _export_stl(stl_path, scale)
        except Exception as e:
            self.report({'ERROR'}, f"export failed: {e}")
            return {'CANCELLED'}
        try:
            subprocess.Popen([prefs.slicer_path, stl_path], close_fds=True, creationflags=_NO_WINDOW)
        except Exception as e:
            self.report({'ERROR'}, f"launch failed: {e}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Sent to PrusaSlicer: {stl_path}")
        return {'FINISHED'}


class SEND_TO_PRUSA_OT_export_only(Operator):
    bl_idname = "send_to_prusa.export_only"
    bl_label = "Export STL Only"
    bl_description = "Just write the STL, don't slice or launch the GUI"

    @classmethod
    def poll(cls, context):
        return bool(_selected_meshes(context))

    def execute(self, context):
        prefs = _prefs(context)
        active = context.active_object
        base = active.name if active and active.type == 'MESH' else "selection"
        stl_path = _export_path(prefs, base)
        scale = _compute_scale(context, prefs)
        try:
            _export_stl(stl_path, scale)
        except Exception as e:
            self.report({'ERROR'}, f"export failed: {e}")
            return {'CANCELLED'}
        self.report({'INFO'}, f"Exported: {stl_path}")
        return {'FINISHED'}


# ---------------------------------------------------------------------------
# Panel
# ---------------------------------------------------------------------------


class SEND_TO_PRUSA_PT_panel(Panel):
    bl_label = "PrusaSlicer"
    bl_idname = "SEND_TO_PRUSA_PT_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = '3D Print'

    def draw(self, context):
        layout = self.layout
        s = _settings(context)
        prefs = _prefs(context)

        sel_count = len(_selected_meshes(context))
        layout.label(text=f"Selected: {sel_count} mesh(es)")

        # Loaded filament status
        loaded = _MATERIALS_CACHE.get("loaded")
        printer = _MATERIALS_CACHE.get("printer")
        box = layout.box()
        box.label(text=f"Printer: {printer or '(refresh)'}", icon='RESTRICT_RENDER_OFF')
        box.label(text=f"Loaded:  {loaded or '(unknown)'}", icon='RADIOBUT_ON')

        # Material selectors
        col = layout.column(align=True)
        col.label(text="Material")
        col.prop(s, "filament", text="")
        col.prop(s, "print_profile", text="")

        # Mismatch warning
        if loaded and s.filament and s.filament not in ("__none__", "") and s.filament != loaded:
            warn = layout.box()
            warn.alert = True
            warn.label(text="Picked filament != loaded!", icon='ERROR')
            warn.label(text="Swap spool, or:", icon='BLANK1')
            warn.operator("send_to_prusa.set_loaded", text=f"Mark loaded = {s.filament[:24]}")

        # Override sliders
        col = layout.column(align=True)
        col.prop(s, "use_overrides")
        sub = col.column(align=True)
        sub.enabled = s.use_overrides
        sub.prop(s, "layer_height")
        sub.prop(s, "fill_density")
        sub.prop(s, "supports")

        # Actions
        col = layout.column(align=True)
        col.scale_y = 1.3
        col.operator("send_to_prusa.slice", icon='PLAY')
        col.scale_y = 1.0
        col.operator("send_to_prusa.open_gui", icon='WINDOW')
        col.operator("send_to_prusa.export_only", icon='FILE_TICK')
        col.operator("send_to_prusa.refresh", icon='FILE_REFRESH')

        # Status / context
        if s.last_status:
            layout.separator()
            layout.label(text=s.last_status, icon='INFO')

        layout.label(text=f"Scale: x{_compute_scale(context, prefs):.3f}")


# ---------------------------------------------------------------------------
# Register
# ---------------------------------------------------------------------------


classes = (
    PrusaSlicerPrefs,
    SendToPrusaSettings,
    SEND_TO_PRUSA_OT_refresh,
    SEND_TO_PRUSA_OT_set_loaded,
    SEND_TO_PRUSA_OT_slice,
    SEND_TO_PRUSA_OT_open_gui,
    SEND_TO_PRUSA_OT_export_only,
    SEND_TO_PRUSA_PT_panel,
)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.send_to_prusa = PointerProperty(type=SendToPrusaSettings)


def unregister():
    del bpy.types.Scene.send_to_prusa
    for c in reversed(classes):
        bpy.utils.unregister_class(c)


if __name__ == "__main__":
    register()
