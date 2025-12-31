from __future__ import annotations

from pathlib import Path
from typing import Optional

from PIL import Image

from .imaging import compose_image, compute_layout
from .models import AppSettings
from .multi_imaging import compose_multi_image, compute_multi_layout, MultiRatioMode, StackAxis
from .parsing import parse_aspect_ratio


def _open_downscaled_multi(paths: list[Path], *, max_src_px: int) -> list[Image.Image]:
    """
    Open multiple images for preview using a *shared* downscale ratio so that
    their relative sizes stay consistent.

    Rule:
    - Compute the scale needed to bring the largest image's max(side) down to max_src_px.
    - Apply that same scale to *all* images (no upscaling).
    """
    opened: list[Image.Image] = []
    try:
        for p in paths:
            opened.append(Image.open(p).convert("RGB"))

        max_side = 0
        for im in opened:
            max_side = max(max_side, im.width, im.height)

        if max_side <= 0 or max_src_px <= 0:
            return opened

        # Scale so that the largest image fits max_src_px on its longest side.
        # Never upscale (scale <= 1.0).
        scale = min(1.0, max_src_px / float(max_side))
        if scale >= 1.0:
            return opened

        out: list[Image.Image] = []
        # Resize copies so callers can close originals reliably.
        for im in opened:
            new_w = max(1, int(round(im.width * scale)))
            new_h = max(1, int(round(im.height * scale)))
            out.append(im.resize((new_w, new_h), Image.LANCZOS))

        # Close originals; return resized copies.
        for im in opened:
            try:
                im.close()
            except Exception:
                pass
        return out
    except Exception:
        for im in opened:
            try:
                im.close()
            except Exception:
                pass
        raise


def _open_downscaled(path: Path, *, max_src_px: int) -> Image.Image:
    img = Image.open(path).convert("RGB")
    # Keep aspect; make the *source* small enough for responsive preview.
    img.thumbnail((max_src_px, max_src_px), Image.LANCZOS)
    return img


def _resize_for_preview(img: Image.Image, *, inner_size: tuple[int, int], max_out_px: int) -> Image.Image:
    """
    Scale the composed preview for display.

    NOTE: We intentionally scale based on the *actual composed output size*,
    not the "inner canvas" size. This keeps preview behavior consistent with
    processing output (just downscaled to fit the UI).
    """
    out_max = max(img.width, img.height)
    if out_max <= 0:
        return img
    if out_max <= max_out_px:
        return img

    scale = max_out_px / float(out_max)
    new_w = max(1, int(round(img.width * scale)))
    new_h = max(1, int(round(img.height * scale)))
    return img.resize((new_w, new_h), Image.LANCZOS)


def render_single_preview(
    path: Path,
    *,
    settings: AppSettings,
    max_src_px: int = 2200,
    max_out_px: int = 900,
) -> Image.Image:
    """
    Renders a low-res preview of the single-image composition.
    """
    ar_w, ar_h = parse_aspect_ratio(settings.aspect_ratio_text)

    img = _open_downscaled(path, max_src_px=max_src_px)

    out = compose_image(
        img,
        ar_w=ar_w,
        ar_h=ar_h,
        occupancy_percent=settings.occupancy_percent,
        border_percent=settings.border_percent,
        border_color=settings.border_color,
        background_color=settings.background_color,
    )

    # Resize based on actual composed output size for WYSIWYG preview.
    return _resize_for_preview(out, inner_size=out.size, max_out_px=max_out_px)


def render_multi_preview(
    paths: list[Path],
    *,
    settings: AppSettings,
    spacing_percent: float,
    stack_offset_percent: float = 0.0,
    ratio_mode: MultiRatioMode = "true_ratio",
    stack_axis_override: Optional[StackAxis] = None,
    max_src_px: int = 2200,
    max_out_px: int = 900,
) -> Image.Image:
    """
    Renders a low-res preview of the multi-image composition.
    """
    ar_w, ar_h = parse_aspect_ratio(settings.aspect_ratio_text)

    imgs: list[Image.Image] = []
    try:
        # Use shared scaling so relative sizes are preserved in preview.
        imgs = _open_downscaled_multi(paths, max_src_px=max_src_px)

        out = compose_multi_image(
            imgs,
            ar_w=ar_w,
            ar_h=ar_h,
            occupancy_percent=settings.occupancy_percent,
            border_percent=settings.border_percent,
            border_color=settings.border_color,
            background_color=settings.background_color,
            spacing_percent=spacing_percent,
            stack_offset_percent=stack_offset_percent,
            ratio_mode=ratio_mode,
            stack_axis_override=stack_axis_override,
        )

        # Resize based on actual composed output size for WYSIWYG preview.
        return _resize_for_preview(out, inner_size=out.size, max_out_px=max_out_px)
    finally:
        for im in imgs:
            try:
                im.close()
            except Exception:
                pass