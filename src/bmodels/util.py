"""Shared pure-Python constants and helpers (no bpy, safe to import anywhere)."""
from __future__ import annotations

import hashlib
from pathlib import Path

IN = 0.0254  # spec units are inches; Blender stores meters internally
LFS_POINTER = b"version https://git-lfs.github.com/spec/v1"
DISCLAIMER = "ILLUSTRATIVE: coordination model, not a contract document"


def sha256_file(path: str | Path) -> str:
    """Streamed SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_font(size: int, bold: bool = False, mono: bool = False):
    """Load DejaVuSans (regular/bold/mono) at `size`, falling back to Pillow's default font."""
    from PIL import ImageFont

    name = "DejaVuSansMono.ttf" if mono else "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.load_default(size=size)


def fit_font(
    draw,
    text: str,
    size: int,
    max_w: float,
    bold: bool = False,
    mono: bool = False,
    min_size: int = 11,
):
    """Shrink `size` down to `min_size` until `text` fits within `max_w` pixels."""
    while size > min_size and draw.textlength(text, font=load_font(size, bold=bold, mono=mono)) > max_w:
        size -= 1
    return load_font(size, bold=bold, mono=mono)


def validate_image_nonblank(
    path: str | Path,
    expected_size: tuple[int, int] | None = None,
    min_stddev: float = 0.003,
) -> dict:
    """Validate that an image file is non-transparent and not uniform/blank across RGB channels.

    Raises ValueError on size mismatch, full transparency, or near-uniform pixel values.
    """
    from PIL import Image, ImageStat

    with Image.open(path) as image:
        image.load()
        if expected_size is not None and image.size != expected_size:
            raise ValueError(f"Wrong image size: {image.size}, expected {expected_size}")
        if image.convert("RGBA").getchannel("A").getextrema()[1] == 0:
            raise ValueError("Render is fully transparent")
        deviation = max(ImageStat.Stat(image.convert("RGB").resize((128, 128))).stddev) / 255
        if deviation < min_stddev:
            raise ValueError("Render appears blank (near-uniform pixels)")
    return {"dimensions_ok": True, "nonblank": True, "pixel_stddev": round(deviation, 6)}


def image_is_blank(path: str | Path, min_stddev: float = 0.003) -> bool:
    """Return True if an image is blank or fully transparent, False otherwise."""
    try:
        validate_image_nonblank(path, expected_size=None, min_stddev=min_stddev)
    except ValueError:
        return True
    return False


def scope_material_key(label: str, material: str | None = None, allow_light: bool = True) -> str:
    """Map a scope label prefix (NEW / REQ'D / REC) to a scope material key."""
    lab = label or ""
    if lab.startswith("NEW"):
        if allow_light and material in ("wrb", "membrane"):
            return "scope_new_light"
        return "scope_new"
    if lab.startswith("REQ'D"):
        return "scope_req"
    if lab.startswith("REC"):
        return "scope_rec"
    return "scope_remain"
