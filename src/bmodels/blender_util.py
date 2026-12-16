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
