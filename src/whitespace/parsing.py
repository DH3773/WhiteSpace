from __future__ import annotations

import re
from typing import Tuple


_AR_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*[:xX]\s*(\d+(?:\.\d+)?)\s*$")


def parse_aspect_ratio(text: str) -> Tuple[float, float]:
    """
    Accepts: "4x5", "4:5", "1080x1350", "1.91x1", etc.
    Returns (w, h) as floats. Interpreted as a ratio only.
    """
    m = _AR_RE.match(text or "")
    if not m:
        raise ValueError("Aspect ratio must look like 4x5, 4:5, or 1080x1350.")
    w = float(m.group(1))
    h = float(m.group(2))
    if w <= 0 or h <= 0:
        raise ValueError("Aspect ratio values must be > 0.")
    return w, h


def parse_percent(text: str, *, name: str, allow_over_100: bool) -> float:
    try:
        v = float(text)
    except Exception as e:
        raise ValueError(f"{name} must be a number.") from e

    if v <= 0:
        raise ValueError(f"{name} must be > 0.")
    if (not allow_over_100) and v > 100:
        raise ValueError(f"{name} must be ≤ 100.")
    return v