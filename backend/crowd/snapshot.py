"""Camera snapshot grabber.

Our cameras are Prince George's County traffic cameras that publish a JPG at a
fixed URL and refresh it about once a minute. grab_snapshot(url) downloads that
JPG into memory and returns the bytes. Nothing is written to disk or Blob, so
there is no copy to clean up afterwards.

If a camera is down, get_image() can fall back to a sample image from Blob
Storage so the demo keeps working.
"""
import logging
import os
import random
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import requests

MAX_IMAGE_BYTES = 4 * 1024 * 1024  # Azure AI Vision limit
SAMPLE_CONTAINER_DEFAULT = "sample-images"


class SnapshotError(Exception):
    """Raised when no image could be downloaded from a camera."""


def image_age_minutes(last_modified_header: str | None) -> float | None:
    """How old the camera image is, from the Last-Modified header (None if unknown)."""
    if not last_modified_header:
        return None
    try:
        modified = parsedate_to_datetime(last_modified_header)
    except (TypeError, ValueError):
        return None
    return round((datetime.now(timezone.utc) - modified).total_seconds() / 60, 1)


def grab_snapshot(url: str) -> tuple[bytes, float | None]:
    """Download the camera's current JPG.

    Returns (image_bytes, age_in_minutes). age_in_minutes is None if the camera
    doesn't send a Last-Modified header.
    """
    if not url:
        raise SnapshotError("No camera URL given")
    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise SnapshotError(f"Could not download camera image: {exc}") from exc

    content_type = response.headers.get("Content-Type", "")
    if not content_type.startswith("image/"):
        raise SnapshotError(f"Camera URL did not return an image (got {content_type or 'unknown type'})")
    if len(response.content) > MAX_IMAGE_BYTES:
        raise SnapshotError("Camera image is larger than the 4 MB Vision limit")

    return response.content, image_age_minutes(response.headers.get("Last-Modified"))


def load_sample_image(store_id: str | None = None) -> bytes:
    """Pick a random image from the sample-images Blob container.

    If a folder named after the store exists (e.g. sample-images/queens-chapel/...),
    images are picked from that folder; otherwise from the whole container.
    Needs the BLOB_CONNECTION_STRING app setting.
    """
    from azure.storage.blob import ContainerClient

    container = ContainerClient.from_connection_string(
        os.environ["BLOB_CONNECTION_STRING"],
        os.environ.get("SAMPLE_CONTAINER", SAMPLE_CONTAINER_DEFAULT),
    )
    names = []
    if store_id:
        names = [b.name for b in container.list_blobs(name_starts_with=f"{store_id}/")]
    if not names:
        names = [b.name for b in container.list_blobs()]
    if not names:
        raise SnapshotError("No sample images found in Blob Storage")

    return container.download_blob(random.choice(names)).readall()


def get_image(camera_url: str | None, store_id: str | None = None,
              use_sample_fallback: bool = True) -> tuple[bytes, dict]:
    """Get an image for a store.

    Returns (image_bytes, info) where info is
      {"source": "live", "imageAgeMinutes": 1.2}  or  {"source": "sample"}.
    Tries the live camera first. If that fails and fallback is on, uses a sample image.
    """
    if camera_url:
        try:
            image, age = grab_snapshot(camera_url)
            return image, {"source": "live", "imageAgeMinutes": age}
        except SnapshotError as exc:
            if not use_sample_fallback:
                raise
            logging.warning("Live snapshot failed for %s, using a sample image: %s", store_id, exc)

    if not use_sample_fallback:
        raise SnapshotError("No camera URL and sample fallback is off")
    return load_sample_image(store_id), {"source": "sample"}
