from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Tuple

from PIL import Image

from typing import Literal, Optional

MultiRatioMode = Literal["true_ratio", "match_ratio"]
StackAxis = Literal["x", "y"]

RGB = Tuple[int, int, int]


def _round_int(x: float) -> int:
    return int(round(x))


@dataclass(frozen=True)
class MultiComputedLayout:
    """
    Layout for a multi-image composition.

    total_size: inner canvas size from aspect+occupancy (excluding border padding)
    border_px: border thickness in pixels computed from total width
    final_size: equals total_size; border may clip if it overflows
    limiting_axis: "w" or "h" for limiting axis decision (based on FIRST image)
    stack_axis: "y" (vertical stacking) or "x" (horizontal stacking)
    center_gap_px: center-to-center gap between adjacent images along stack axis (in inner canvas pixels)
    centers: per-image center positions along the stack axis, in INNER canvas coordinates
    """

    total_size: tuple[int, int]
    border_px: int
    limiting_axis: str  # "w" or "h"
    stack_axis: str  # "x" or "y"
    center_gap_px: int
    centers: tuple[int, ...]

    @property
    def final_size(self) -> tuple[int, int]:
        return self.total_size


def _compute_centers(n: int, inner_len: int, center_gap_px: int) -> tuple[int, ...]:
    """
    Place centers with a constant center-to-center gap, then shift to group-center them.
    Works for any n>=1. Centers are returned in INNER canvas coordinates [0..inner_len].
    """
    if n <= 0:
        raise ValueError("At least one image is required.")
    if inner_len <= 0:
        raise ValueError("Invalid inner canvas length.")

    # Base positions: 0, gap, 2*gap, ...
    base = [i * center_gap_px for i in range(n)]
    # Group center (average of first/last for equally spaced points)
    group_center = (base[0] + base[-1]) / 2.0
    target_center = inner_len / 2.0
    shift = target_center - group_center
    centers = tuple(_round_int(p + shift) for p in base)
    return centers


def compute_multi_layout(
    photo_sizes: Iterable[tuple[int, int]],
    *,
    first_photo_size: tuple[int, int],
    ar_w: float,
    ar_h: float,
    occupancy_percent: float,
    border_percent: float,
    spacing_percent: float,
    stack_offset_percent: float = 0.0,
    stack_axis_override: Optional[StackAxis] = None,
) -> MultiComputedLayout:
    """
    Multi-image layout per Issue #7 spec:

    - Limiting axis and stacking direction are determined from FIRST photo AR vs target AR.
      If width is limiting => stack vertically (y). If height is limiting => stack horizontally (x).
    - Inner canvas size is based on target AR and occupancy, using the image that is largest on the limiting axis.
    - Border thickness is computed from inner canvas width.
    - Spacing percent is center-to-center along the stacking axis, expressed as % of the INNER stacking dimension.
    - Overflows are allowed; we don't fail for "bad" spacing/border; content can clip at edges.
    """
    sizes = list(photo_sizes)
    if not sizes:
        raise ValueError("At least one photo is required.")
    if ar_w <= 0 or ar_h <= 0:
        raise ValueError("Invalid aspect ratio.")
    if occupancy_percent <= 0:
        raise ValueError("Occupancy must be > 0.")
    if border_percent < 0:
        raise ValueError("Border percent must be ≥ 0.")
    if spacing_percent < 0:
        raise ValueError("Spacing percent must be ≥ 0.")

    first_w, first_h = first_photo_size
    if first_w <= 0 or first_h <= 0:
        raise ValueError("Invalid first photo dimensions.")

    occ = occupancy_percent / 100.0
    target_ar = ar_w / ar_h
    first_ar = first_w / first_h

    # Decide initial stack axis from first image (default behavior)
    default_stack_axis: StackAxis = "y" if (first_ar >= target_ar) else "x"

    # Apply override if provided
    stack_axis = stack_axis_override if stack_axis_override in ("x", "y") else default_stack_axis

    # Derive limiting axis from stack axis (vertical stack => width limiting; horizontal stack => height limiting)
    limiting_axis = "w" if stack_axis == "y" else "h"

    # Compute canvas size using the image largest on the limiting axis
    if limiting_axis == "w":
        max_lim = max(w for (w, _h) in sizes)
        total_w = max_lim / occ
        total_h = total_w * (ar_h / ar_w)
    else:
        max_lim = max(h for (_w, h) in sizes)
        total_h = max_lim / occ
        total_w = total_h * (ar_w / ar_h)

    total_w_i = max(1, _round_int(total_w))
    total_h_i = max(1, _round_int(total_h))

    border_px = max(0, _round_int((border_percent / 100.0) * total_w_i))

    # Spacing is center-to-center, as % of INNER stack dimension
    inner_stack_len = total_h_i if stack_axis == "y" else total_w_i
    center_gap_px = _round_int((spacing_percent / 100.0) * inner_stack_len)

    centers = _compute_centers(len(sizes), inner_stack_len, center_gap_px)

    offset_px = _round_int((stack_offset_percent / 100.0) * inner_stack_len)
    if offset_px != 0:
        centers = tuple(c + offset_px for c in centers)

    return MultiComputedLayout(
        total_size=(total_w_i, total_h_i),
        border_px=border_px,
        limiting_axis=limiting_axis,
        stack_axis=stack_axis,
        center_gap_px=center_gap_px,
        centers=centers,
    )


def _center_crop_along_axis(
    img: Image.Image, *, limiting_axis: str, max_w: int, max_h: int
) -> Image.Image:
    """
    Crop ONLY along the limiting axis to fit within (max_w, max_h).
    - limiting_axis == "w": crop width to <= max_w, keep full height (no height crop)
    - limiting_axis == "h": crop height to <= max_h, keep full width (no width crop)
    """
    img = img.convert("RGB")
    w, h = img.size

    if limiting_axis == "w":
        crop_w = min(w, max_w)
        left = (w - crop_w) // 2
        box = (left, 0, left + crop_w, h)
        return img.crop(box)

    if limiting_axis == "h":
        crop_h = min(h, max_h)
        top = (h - crop_h) // 2
        box = (0, top, w, top + crop_h)
        return img.crop(box)

    raise ValueError("Invalid limiting axis (expected 'w' or 'h').")


def _scale_down_to_cross_axis(img: Image.Image, *, stack_axis: str, target_cross_px: int) -> Image.Image:
    if target_cross_px <= 0:
        return img
    w, h = img.size
    cross = w if stack_axis == "y" else h  # vertical stack => cross is width; horizontal stack => cross is height
    if cross <= target_cross_px:
        return img  # no upscaling
    scale = target_cross_px / float(cross)
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))
    return img.resize((new_w, new_h), Image.LANCZOS)


def compose_multi_image(
    images: list[Image.Image],
    *,
    ar_w: float,
    ar_h: float,
    occupancy_percent: float,
    border_percent: float,
    border_color: RGB,
    background_color: RGB,
    spacing_percent: float,
    stack_offset_percent: float = 0.0,
    ratio_mode: MultiRatioMode = "true_ratio",
    stack_axis_override: Optional[StackAxis] = None,
) -> Image.Image:
    """
    Compose N images on a single canvas.

    Spec (v1):
    - No scaling.
    - Limiting axis + stacking direction determined by FIRST image.
    - Canvas size derived from target AR and occupancy, using the image with the largest limiting dimension.
    - Spacing is center-to-center, as % of INNER stack axis length.
    - Each image gets its own border (global thickness based on overall canvas width).
    - Images are centered in cross-axis; centers along stack axis are group-centered.
    - If border/spacing causes overflow, allow clipping at canvas edges.
    """
    if not images:
        raise ValueError("At least one image is required.")

    imgs = [im.convert("RGB") for im in images]

    # Decide effective stack axis (default is inferred from first image vs target AR)
    # We'll compute layout once to know what stack axis would be, then possibly scale and recompute.
    sizes0 = [im.size for im in imgs]
    pre_layout = compute_multi_layout(
        sizes0,
        first_photo_size=sizes0[0],
        ar_w=ar_w,
        ar_h=ar_h,
        occupancy_percent=occupancy_percent,
        border_percent=border_percent,
        spacing_percent=spacing_percent,
        stack_axis_override=stack_axis_override,
    )
    effective_stack_axis = pre_layout.stack_axis

    if ratio_mode == "match_ratio":
        # target cross-axis is the smallest cross-axis among images (downscale-only)
        if effective_stack_axis == "y":
            target_cross = min(w for (w, _h) in sizes0)
        else:
            target_cross = min(h for (_w, h) in sizes0)
        imgs = [_scale_down_to_cross_axis(im, stack_axis=effective_stack_axis, target_cross_px=target_cross) for im in imgs]

    sizes = [im.size for im in imgs]
    layout = compute_multi_layout(
        sizes,
        first_photo_size=sizes[0],
        ar_w=ar_w,
        ar_h=ar_h,
        occupancy_percent=occupancy_percent,
        border_percent=border_percent,
        spacing_percent=spacing_percent,
        stack_offset_percent=stack_offset_percent,
        stack_axis_override=stack_axis_override,
    )

    inner_w, inner_h = layout.total_size
    b = layout.border_px

    canvas = Image.new("RGB", (inner_w, inner_h), color=background_color)

    # Cross-axis center (inner coords)
    cross_center_x = inner_w // 2
    cross_center_y = inner_h // 2

    for im, center_pos in zip(imgs, layout.centers, strict=True):
        # Crop only along limiting axis to be no larger than the inner canvas in that axis.
        cropped = _center_crop_along_axis(
            im,
            limiting_axis=layout.limiting_axis,
            max_w=inner_w,
            max_h=inner_h,
        )
        cw, ch = cropped.size

        if layout.stack_axis == "y":
            # vertical stacking: center x fixed, y varies
            cx = cross_center_x
            cy = center_pos
        else:
            # horizontal stacking: center y fixed, x varies
            cx = center_pos
            cy = cross_center_y

        # Paste top-left in INNER coords
        px_inner = cx - (cw // 2)
        py_inner = cy - (ch // 2)

        # Border plate behind photo (may clip)
        if b > 0:
            border_plate = Image.new("RGB", (cw + 2 * b, ch + 2 * b), color=border_color)
            canvas.paste(border_plate, (px_inner - b, py_inner - b))

        canvas.paste(cropped, (px_inner, py_inner))

    return canvas