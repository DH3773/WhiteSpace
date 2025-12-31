from __future__ import annotations

import logging
from pathlib import Path


def get_destination_logger(destination_dir: Path) -> logging.Logger:
    """
    Logger that appends to destination_dir/whitespace.log.
    Uses a unique name per destination so concurrent runs don't collide too badly.
    """
    destination_dir.mkdir(parents=True, exist_ok=True)
    log_path = destination_dir / "whitespace.log"

    logger_name = f"whitespace.dest.{str(log_path)}"
    logger = logging.getLogger(logger_name)
    logger.setLevel(logging.INFO)

    if not logger.handlers:
        handler = logging.FileHandler(log_path, encoding="utf-8")
        formatter = logging.Formatter(
            fmt="%(asctime)s %(levelname)s %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        logger.propagate = False

    return logger