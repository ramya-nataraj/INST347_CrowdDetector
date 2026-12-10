import logging
import os
from pathlib import Path
from typing import Any


def map_crowd_to_percent(crowd_signal: Any) -> int:
    """
    Convert a crowd label ('small', 'average', 'large') or numeric count/rating
    into an estimated capacity percentage (0-100).
    Adjust thresholds to match the capacity rules you share with your team.
    """
    if isinstance(crowd_signal, bool):
        raise TypeError("Unsupported crowd signal type: bool")

    # Handle text labels returned by the classifier (supporting 'average' and 'medium' as aliases)
    if isinstance(crowd_signal, str):
        normalized = crowd_signal.strip().lower()
        label_map = {
            "small": 25,
            "average": 55,
            "medium": 55,
            "large": 90,
        }
        if normalized in label_map:
            return label_map[normalized]
        raise ValueError(f"Unsupported crowd label: '{crowd_signal}'")

    # Handle numeric counts or ratings (e.g., detected people/vehicles or 1-10 scale)
    if isinstance(crowd_signal, (int, float)):
        clamped = max(0.0, min(100.0, float(crowd_signal)))
        if clamped < 15:
            return 25
        if clamped < 40:
            return 55
        return 90

    raise TypeError(f"Unsupported crowd signal type: {type(crowd_signal).__name__}")


def cleanup_temp_image(file_path: str | os.PathLike) -> bool:
    """
    Delete a temporary image file after analysis and verify no temp copy remains on disk.
    Returns True if the file is absent after cleanup, False if deletion failed.
    """
    target = Path(file_path)

    try:
        if target.is_symlink() or target.exists():
            target.unlink()

        if target.is_symlink() or target.exists():
            logging.warning("Temp file still exists after unlink attempt: %s", target)
            return False

        logging.info("Verified temp image removed: %s", target)
        return True

    except OSError as exc:
        logging.error("Failed to delete temp image '%s': %s", target, exc)
        return False