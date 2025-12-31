from __future__ import annotations

from pathlib import Path
from typing import Iterable, Optional

from PIL import Image

from .imaging import compose_image
from .logging_utils import get_destination_logger
from .models import AppSettings, FileResult, ProcessingReport, ProgressCallback
from .multi_imaging import compose_multi_image, MultiRatioMode, StackAxis
from .parsing import parse_aspect_ratio


def _output_path(src: Path, destination_dir: Path, suffix: str) -> Path:
    return destination_dir / f"{src.stem}{suffix}.jpg"


def process_images(
    *,
    files: Iterable[Path],
    settings: AppSettings,
    on_progress: Optional[ProgressCallback] = None,
) -> ProcessingReport:
    destination = settings.destination_dir
    destination.mkdir(parents=True, exist_ok=True)
    logger = get_destination_logger(destination)

    # Parse aspect ratio once
    ar_w, ar_h = parse_aspect_ratio(settings.aspect_ratio_text)

    files_list = [Path(p) for p in files]
    total = len(files_list)
    results: list[FileResult] = []

    done = 0
    for src in files_list:
        out: Optional[Path] = None
        try:
            out = _output_path(src, destination, settings.suffix)

            with Image.open(src) as img:
                final = compose_image(
                    img,
                    ar_w=ar_w,
                    ar_h=ar_h,
                    occupancy_percent=settings.occupancy_percent,
                    border_percent=settings.border_percent,
                    border_color=settings.border_color,
                    background_color=settings.background_color,
                )
                final.save(out, format="JPEG", quality=settings.jpeg_quality, optimize=True)

            results.append(FileResult(source=src, output=out, ok=True))
        except Exception as e:
            msg = f"{type(e).__name__}: {e}"
            logger.exception("Failed processing %s: %s", str(src), msg)
            results.append(FileResult(source=src, output=out, ok=False, error=msg))
        finally:
            done += 1
            if on_progress:
                on_progress(done, total, src)

    succeeded = sum(1 for r in results if r.ok)
    failed = total - succeeded
    return ProcessingReport(total=total, succeeded=succeeded, failed=failed, results=results)


def process_multi_images(
    *,
    files: list[Path],
    settings: AppSettings,
    spacing_percent: float,
    stack_offset_percent: float = 0.0,
    output_path: Path,
    ratio_mode: MultiRatioMode = "true_ratio",
    stack_axis_override: Optional[StackAxis] = None,
) -> FileResult:
    """
    Compose multiple images into ONE output (multi-image tab).

    - Fails the whole composition if any input fails.
    - Uses settings.jpeg_quality etc.
    """
    destination = settings.destination_dir
    destination.mkdir(parents=True, exist_ok=True)
    logger = get_destination_logger(destination)

    # Parse aspect ratio once
    ar_w, ar_h = parse_aspect_ratio(settings.aspect_ratio_text)

    out: Optional[Path] = None
    try:
        if len(files) < 2:
            raise ValueError("Please add at least two images for multi-image mode.")

        out = output_path

        opened: list[Image.Image] = []
        try:
            for p in files:
                img = Image.open(p)
                opened.append(img)

            final = compose_multi_image(
                opened,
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
            final.save(out, format="JPEG", quality=settings.jpeg_quality, optimize=True)

        finally:
            # Ensure we close all opened images
            for im in opened:
                try:
                    im.close()
                except Exception:
                    pass

        return FileResult(source=files[0], output=out, ok=True)
    except Exception as e:
        msg = f"{type(e).__name__}: {e}"
        logger.exception("Failed multi-image composition: %s", msg)
        return FileResult(source=files[0] if files else Path("<none>"), output=out, ok=False, error=msg)