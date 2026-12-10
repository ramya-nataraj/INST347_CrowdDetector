"""One capture run: for every camera, grab -> upload to Blob -> classify -> save.

Each store is processed on its own, so one broken camera never stops the others.

Cost savers:
  * If a camera's image hasn't changed since the last run (same bytes), the store
    is skipped: no upload and no OpenAI call.
  * If the camera's Last-Modified time is older than STALE_IMAGE_MINUTES
    (default 15), the camera is treated as frozen and the store is marked stale.
"""
import hashlib
import logging
import os
from datetime import datetime, timezone

from . import db
from .cameras import CAMERAS
from .classifier import classify_frame
from .snapshot import grab_snapshot
from .storage import delete_old_frames, upload_frame


def _stale_limit_minutes() -> float:
    return float(os.environ.get("STALE_IMAGE_MINUTES", "15"))


def capture_store(store_id: str, camera: dict, save: bool = True) -> dict:
    """Process one camera. Returns a short summary dict for logging / the test endpoint."""
    now = datetime.now(timezone.utc)
    try:
        image, age_minutes = grab_snapshot(camera["cameraUrl"])

        if age_minutes is not None and age_minutes > _stale_limit_minutes():
            raise RuntimeError(f"Camera image is {age_minutes} minutes old (camera may be frozen)")

        image_hash = hashlib.sha1(image).hexdigest()
        if save and db.latest_image_hash(store_id) == image_hash:
            return {"storeId": store_id, "status": "skipped", "reason": "camera image unchanged"}

        result = classify_frame(image, camera.get("name"), camera.get("maxVehicles", 40))

        if not save:  # dry run for testing: nothing is uploaded or written
            return {"storeId": store_id, "status": "dry-run", "imageAgeMinutes": age_minutes, **result}

        frame = upload_frame(store_id, image, now)
        frame["imageHash"] = image_hash
        reading = db.save_result(store_id, result, frame, now)
        try:
            removed = delete_old_frames(store_id, frame["imageBlob"])
            if removed:
                logging.info("Deleted %d old frame(s) for %s", removed, store_id)
        except Exception as exc:  # cleanup failing should never break a capture
            logging.warning("Could not delete old frames for %s: %s", store_id, exc)
        return {"storeId": store_id, "status": "ok", "imageAgeMinutes": age_minutes, **reading}

    except Exception as exc:  # any failure: keep last value, mark it stale, move on
        logging.warning("Capture failed for %s: %s", store_id, exc)
        if save:
            try:
                db.mark_stale(store_id, str(exc), now)
            except Exception as db_exc:
                logging.error("Could not mark %s stale: %s", store_id, db_exc)
        return {"storeId": store_id, "status": "error", "error": str(exc)[:300]}


def capture_all(save: bool = True, only_store: str | None = None) -> list[dict]:
    """Run one capture for every camera (or just one store)."""
    summaries = []
    for store_id, camera in CAMERAS.items():
        if only_store and store_id != only_store:
            continue
        summary = capture_store(store_id, camera, save=save)
        logging.info("Capture %s: %s", store_id, {k: summary.get(k) for k in
                                                   ("status", "level", "capacityPct", "error", "reason")})
        summaries.append(summary)
    return summaries
