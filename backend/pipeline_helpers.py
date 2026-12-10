import base64
import logging
import os
from pathlib import Path
import subprocess
from typing import Any
import urllib.request

from openai import AzureOpenAI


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


def capture_camera_frame(stream_url: str, output_path: Path) -> None:
    """Save a snapshot from a direct image URL or capture 1 frame via ffmpeg."""
    clean_url = stream_url.lower().split("?")[0]
    if clean_url.endswith((".jpg", ".jpeg", ".png", ".webp")):
        urllib.request.urlretrieve(stream_url, output_path)
        return

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            stream_url,
            "-vframes",
            "1",
            "-q:v",
            "2",
            str(output_path),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=15,
        check=True,
    )


def classify_crowd_image(client: AzureOpenAI, deployment: str, image_path: Path) -> str:
    """Classify crowd density as 'small', 'average', or 'large' using Azure OpenAI Vision."""
    encoded_image = base64.b64encode(image_path.read_bytes()).decode("utf-8")

    response = client.chat.completions.create(
        model=deployment,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a retail crowd analysis assistant. Classify the crowd density "
                    "in the image strictly as one word: small, average, or large."
                ),
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": "Classify the crowd density in this store frame as small, average, or large.",
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{encoded_image}"},
                    },
                ],
            },
        ],
        max_tokens=10,
    )

    label = (response.choices[0].message.content or "").strip().lower().rstrip(".")
    if label == "medium":
        return "average"
    if label in {"small", "average", "large"}:
        return label
    raise ValueError(f"Unexpected crowd classification label: '{label}'")
