"""Shared Blender (`bpy`) helpers for device configuration and temporary material overrides."""
from __future__ import annotations

from contextlib import contextmanager


def configure_device(bpy, scene, backend: str) -> None:
    """Configure Cycles compute backend; fail loudly if a requested GPU backend has no devices."""
    scene.cycles.device = "CPU"
    if backend == "CPU":
        return
    preferences = bpy.context.preferences.addons["cycles"].preferences
    preferences.compute_device_type = backend
    preferences.get_devices()
    found = False
    for device in preferences.devices:
        device.use = device.type == backend
        found |= device.use
    if not found:
        raise ValueError(f"No {backend} device found; refusing to fall back to CPU")
    scene.cycles.device = "GPU"


@contextmanager
def override_materials(scene, material_fn):
    """Temporarily replace mesh materials with `material_fn(obj)` and always restore originals."""
    originals = {
        o.name: list(o.data.materials)
        for o in scene.objects
        if o.type == "MESH" and o.data is not None
    }
    try:
        for o in scene.objects:
            if o.type != "MESH" or o.data is None:
                continue
            o.data.materials.clear()
            o.data.materials.append(material_fn(o))
        yield
    finally:
        for o in scene.objects:
            if o.type != "MESH" or o.data is None or o.name not in originals:
                continue
            o.data.materials.clear()
            for mat in originals[o.name]:
                o.data.materials.append(mat)


def assemble_specs_to_glb(spec_blends, out_glb, tag_fn=None) -> tuple[int, bytes]:
    """Load mesh objects from multiple built `.blend` files into one clean scene and export a GLB.

    `spec_blends` is a mapping or iterable of `(collection_key, blend_path)`.
    Optional `tag_fn(collection_key, obj)` tags custom properties on each linked mesh before export.
    Returns `(mesh_count, glb_bytes)`.
    """
    from pathlib import Path

    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    items = spec_blends.items() if isinstance(spec_blends, dict) else list(spec_blends)
    count = 0
    for key, blend_path in items:
        coll = bpy.data.collections.new(str(key))
        sc.collection.children.link(coll)
        with bpy.data.libraries.load(str(blend_path), link=False) as (src, dst):
            dst.objects = list(src.objects)
        for obj in dst.objects:
            if obj is None or obj.type != "MESH":
                continue
            coll.objects.link(obj)
            if tag_fn is not None:
                tag_fn(key, obj)
            count += 1
    for obj in sc.objects:
        obj.select_set(obj.type == "MESH")
    dest = Path(out_glb)
    dest.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(dest),
        use_selection=True,
        export_extras=True,
        export_apply=True,
        export_yup=True,
        export_cameras=False,
        export_lights=False,
    )
    return count, dest.read_bytes()
