"""Upload camera frames to Blob Storage.

Frames go to a private container (default "camera-frames") as
  <storeId>/<YYYYMMDDTHHMMSSZ>.jpg
and we return the blob name plus a short-lived read-only link (SAS URL) the
website can use to show the latest image without the container being public.

Privacy: after each successful capture, older frames for that store are
deleted, so only the newest snapshot per store is kept.

App settings: BLOB_CONNECTION_STRING (required), FRAMES_CONTAINER (optional),
FRAME_LINK_HOURS (optional, default 2).
"""
import os
from datetime import datetime, timedelta, timezone

FRAMES_CONTAINER_DEFAULT = "camera-frames"
_container = None


def _frames_container():
    global _container
    if _container is None:
        from azure.core.exceptions import ResourceExistsError
        from azure.storage.blob import BlobServiceClient

        service = BlobServiceClient.from_connection_string(os.environ["BLOB_CONNECTION_STRING"])
        _container = service.get_container_client(
            os.environ.get("FRAMES_CONTAINER", FRAMES_CONTAINER_DEFAULT))
        try:
            _container.create_container()  # private by default
        except ResourceExistsError:
            pass
    return _container


def upload_frame(store_id: str, image_bytes: bytes, captured_at: datetime) -> dict:
    """Upload one frame. Returns {"imageBlob": "<container>/<name>", "imageUrl": "<SAS link>"}."""
    from azure.storage.blob import BlobSasPermissions, ContentSettings, generate_blob_sas

    container = _frames_container()
    blob_name = f"{store_id}/{captured_at.strftime('%Y%m%dT%H%M%SZ')}.jpg"
    blob = container.get_blob_client(blob_name)
    blob.upload_blob(image_bytes, overwrite=True,
                     content_settings=ContentSettings(content_type="image/jpeg"))

    image_url = None
    account_key = getattr(container.credential, "account_key", None)
    if account_key:  # SAS links need the account key from the connection string
        hours = float(os.environ.get("FRAME_LINK_HOURS", "2"))
        sas = generate_blob_sas(
            account_name=container.account_name,
            container_name=container.container_name,
            blob_name=blob_name,
            account_key=account_key,
            permission=BlobSasPermissions(read=True),
            expiry=datetime.now(timezone.utc) + timedelta(hours=hours),
        )
        image_url = f"{blob.url}?{sas}"

    return {"imageBlob": f"{container.container_name}/{blob_name}", "imageUrl": image_url}

def delete_old_frames(store_id: str, keep_blob: str) -> int:
    """Delete every frame for this store except the one we just saved.

    keep_blob is the "imageBlob" value from upload_frame, e.g.
    "camera-frames/national-harbor/20261210T200009Z.jpg".
    Returns how many old frames were deleted.
    """
    container = _frames_container()
    prefix = container.container_name + "/"
    keep = keep_blob[len(prefix):] if keep_blob.startswith(prefix) else keep_blob

    deleted = 0
    for b in container.list_blobs(name_starts_with=f"{store_id}/"):
        if b.name != keep:
            container.delete_blob(b.name)
            deleted += 1
    return deleted
