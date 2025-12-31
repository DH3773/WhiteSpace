from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Tuple

RGB = Tuple[int, int, int]


@dataclass(frozen=True)
class AppSettings:
    aspect_ratio_text: str
    occupancy_percent: float
    border_percent: float
    border_color: RGB
    background_color: RGB
    destination_dir: Path
    suffix: str = "_bordered"
    jpeg_quality: int = 100


@dataclass(frozen=True)
class FileResult:
    source: Path
    output: Optional[Path]
    ok: bool
    error: Optional[str] = None


@dataclass(frozen=True)
class ProcessingReport:
    total: int
    succeeded: int
    failed: int
    results: list[FileResult]


ProgressCallback = Callable[[int, int, Path], None]