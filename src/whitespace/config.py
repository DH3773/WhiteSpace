from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Tuple

from .models import AppSettings, RGB


def _app_config_dir(app_name: str = "WhiteSpace") -> Path:
    # Windows: %APPDATA%\WhiteSpace
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / app_name

    # macOS: ~/Library/Application Support/WhiteSpace
    home = Path.home()
    mac_dir = home / "Library" / "Application Support"
    if mac_dir.exists():
        return mac_dir / app_name

    # Linux/other: ~/.config/WhiteSpace
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / app_name
    return home / ".config" / app_name


def settings_path() -> Path:
    return _app_config_dir() / "settings.json"


def _rgb_to_list(c: RGB) -> list[int]:
    return [int(c[0]), int(c[1]), int(c[2])]


def _list_to_rgb(v: Any, default: RGB) -> RGB:
    if (
        isinstance(v, (list, tuple))
        and len(v) == 3
        and all(isinstance(x, (int, float)) for x in v)
    ):
        r, g, b = (int(v[0]), int(v[1]), int(v[2]))
        r = max(0, min(255, r))
        g = max(0, min(255, g))
        b = max(0, min(255, b))
        return (r, g, b)
    return default


def _defaults(default_destination: Path) -> Tuple[AppSettings, AppSettings]:
    """
    Returns (single_defaults, multi_defaults)
    Multi defaults start equal to single defaults.
    """
    base = AppSettings(
        aspect_ratio_text="4x5",
        occupancy_percent=100.0,
        border_percent=0.0,
        border_color=(0, 0, 0),
        background_color=(255, 255, 255),
        destination_dir=default_destination,
    )
    return base, base


def load_settings(*, default_destination: Path) -> Tuple[AppSettings, AppSettings]:
    """
    Returns (single_settings, multi_settings).

    Backwards-compatible:
    - If settings.json is in the old flat format, we treat it as "single" and copy to "multi".
    """
    single_defaults, multi_defaults = _defaults(default_destination)

    p = settings_path()
    if not p.exists():
        return single_defaults, multi_defaults

    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return single_defaults, multi_defaults

    # Shared fields (always loaded from root for both)
    shared_border_color = _list_to_rgb(raw.get("border_color"), single_defaults.border_color)
    shared_bg_color = _list_to_rgb(raw.get("background_color"), single_defaults.background_color)
    shared_dest = Path(str(raw.get("destination_dir", str(default_destination))))

    # New format: raw["single"], raw["multi"]
    if isinstance(raw.get("single"), dict) or isinstance(raw.get("multi"), dict):
        single_raw = raw.get("single") or {}
        multi_raw = raw.get("multi") or {}

        single_aspect = str(single_raw.get("aspect_ratio_text", single_defaults.aspect_ratio_text))
        single_occupancy = float(single_raw.get("occupancy_percent", single_defaults.occupancy_percent))
        single_border_pct = float(single_raw.get("border_percent", single_defaults.border_percent))

        multi_aspect = str(multi_raw.get("aspect_ratio_text", multi_defaults.aspect_ratio_text))
        multi_occupancy = float(multi_raw.get("occupancy_percent", multi_defaults.occupancy_percent))
        multi_border_pct = float(multi_raw.get("border_percent", multi_defaults.border_percent))

        single = AppSettings(
            aspect_ratio_text=single_aspect,
            occupancy_percent=single_occupancy,
            border_percent=single_border_pct,
            border_color=shared_border_color,
            background_color=shared_bg_color,
            destination_dir=shared_dest,
        )
        multi = AppSettings(
            aspect_ratio_text=multi_aspect,
            occupancy_percent=multi_occupancy,
            border_percent=multi_border_pct,
            border_color=shared_border_color,
            background_color=shared_bg_color,
            destination_dir=shared_dest,
        )
        return single, multi

    # Old flat format: treat as single and copy to multi
    aspect = str(raw.get("aspect_ratio_text", single_defaults.aspect_ratio_text))
    occupancy = float(raw.get("occupancy_percent", single_defaults.occupancy_percent))
    border_pct = float(raw.get("border_percent", single_defaults.border_percent))

    single = AppSettings(
        aspect_ratio_text=aspect,
        occupancy_percent=occupancy,
        border_percent=border_pct,
        border_color=shared_border_color,
        background_color=shared_bg_color,
        destination_dir=shared_dest,
    )
    multi = AppSettings(
        aspect_ratio_text=aspect,
        occupancy_percent=occupancy,
        border_percent=border_pct,
        border_color=shared_border_color,
        background_color=shared_bg_color,
        destination_dir=shared_dest,
    )
    return single, multi


def save_settings(*, single: AppSettings, multi: AppSettings) -> None:
    """
    Saves settings in the new format with separate single/multi core fields.
    Colors + destination are treated as shared and written once at the root.
    """
    p = settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)

    data: Dict[str, Any] = {
        "single": {
            "aspect_ratio_text": single.aspect_ratio_text,
            "occupancy_percent": single.occupancy_percent,
            "border_percent": single.border_percent,
        },
        "multi": {
            "aspect_ratio_text": multi.aspect_ratio_text,
            "occupancy_percent": multi.occupancy_percent,
            "border_percent": multi.border_percent,
        },
        # shared
        "border_color": _rgb_to_list(single.border_color),
        "background_color": _rgb_to_list(single.background_color),
        "destination_dir": str(single.destination_dir),
    }
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")