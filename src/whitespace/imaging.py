from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

from PIL import Image

RGB = Tuple[int, int, int]


@dataclass(frozen=True)
class ComputedLayout:
    photo_size: Tuple[int, int]
    total_size: Tuple[int, int]  # canvas size from aspect+occupancy (excluding any border padding)
    border_px: int               # computed from total width
    cropped_photo_box: Tuple[int, int, int, int]  # crop box on source photo (L, T, R, B)
    paste_pos: Tuple[int, int]                    # paste position on the TOTAL canvas
    paste_size: Tuple[int, int]                   # cropped photo size (w, h)

    @property
    def final_size(self) -> Tuple[int, int]:
        # Final canvas is the inner canvas; border may clip if it overflows.
        return self.total_size


def _round_int(x: float) -> int:
    return int(round(x))


def compute_layout(
    photo_w: int,
    photo_h: int,
    ar_w: float,
    ar_h: float,
    occupancy_percent: float,
    border_percent: float,
) -> ComputedLayout:
    """
    Computes the total canvas size (total_size) and how the photo is cropped/pasted onto it
    using ONLY aspect ratio + occupancy.

    Border thickness is computed from total width. The border may clip if it exceeds the canvas;
    it does NOT change canvas size.
    """
    if photo_w <= 0 or photo_h <= 0:
        raise ValueError("Invalid photo dimensions.")
    if ar_w <= 0 or ar_h <= 0:
        raise ValueError("Invalid aspect ratio.")
    if occupancy_percent <= 0:
        raise ValueError("Occupancy must be > 0.")
    if border_percent < 0:
        raise ValueError("Border percent must be ≥ 0.")

    occ = occupancy_percent / 100.0
    target_ar = ar_w / ar_h
    photo_ar = photo_w / photo_h

    # Determine limiting axis per spec:
    if photo_ar >= target_ar:
        total_w = photo_w / occ
        total_h = total_w * (ar_h / ar_w)
    else:
        total_h = photo_h / occ
        total_w = total_h * (ar_w / ar_h)

    total_w_i = max(1, _round_int(total_w))
    total_h_i = max(1, _round_int(total_h))

    # Border thickness is % of total width (horizontal axis)
    border_px = max(0, _round_int((border_percent / 100.0) * total_w_i))

    # Crop box: if total canvas is smaller than photo, crop to fit total canvas.
    crop_w = min(photo_w, total_w_i)
    crop_h = min(photo_h, total_h_i)

    left = (photo_w - crop_w) // 2
    top = (photo_h - crop_h) // 2
    right = left + crop_w
    bottom = top + crop_h

    paste_x = (total_w_i - crop_w) // 2
    paste_y = (total_h_i - crop_h) // 2

    return ComputedLayout(
        photo_size=(photo_w, photo_h),
        total_size=(total_w_i, total_h_i),
        border_px=border_px,
        cropped_photo_box=(left, top, right, bottom),
        paste_pos=(paste_x, paste_y),
        paste_size=(crop_w, crop_h),
    )


def compose_image(
    img: Image.Image,
    *,
    ar_w: float,
    ar_h: float,
    occupancy_percent: float,
    border_percent: float,
    border_color: RGB,
    background_color: RGB,
) -> Image.Image:
    """
    Output layering (outside -> inside): background -> border -> photo.

    - total canvas is determined by aspect+occupancy (photo never scaled; cropped if needed)
    - border thickness computed from total width
    - canvas size is NOT expanded for the border; excess border simply clips at edges
    - border never overlaps photo (photo pasted on top)
    """
    img = img.convert("RGB")
    pw, ph = img.size
    layout = compute_layout(pw, ph, ar_w, ar_h, occupancy_percent, border_percent)

    b = layout.border_px
    final_w, final_h = layout.total_size

    # Background fills entire final output
    canvas = Image.new("RGB", (final_w, final_h), color=background_color)

    cropped = img.crop(layout.cropped_photo_box)
    px, py = layout.paste_pos
    cw, ch = layout.paste_size

    # Border plate behind photo (may clip against canvas bounds)
    if b > 0:
        border_plate = Image.new("RGB", (cw + 2 * b, ch + 2 * b), color=border_color)
        canvas.paste(border_plate, (px - b, py - b))

    # Photo on top
    canvas.paste(cropped, (px, py))

    return canvas