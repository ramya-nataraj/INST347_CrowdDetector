"""Save capture results to Cosmos DB in the shape the website already reads.

  readings container (partition /storeId):
    {"id", "storeId", "level", "capacityPct", "timestamp", "source": "camera",
     "vehicleCount", "peopleCount", "labels", "reason", "method", "model", "imageBlob"}

  stores container (partition /id): we only update the "latest" field:
    {"level", "capacityPct", "status": "ok", "updatedAt",
     "vehicleCount", "peopleCount", "labels", "imageBlob", "imageUrl"}

These match function_app.py (READING_FIELDS / shape_store) and data/mock-data.json.

App settings: COSMOS_CONNECTION_STRING (required), COSMOS_DB_NAME,
STORES_CONTAINER, READINGS_CONTAINER (optional, same defaults as function_app.py).
"""
import os
from datetime import datetime

_containers = None


def _cosmos():
    global _containers
    if _containers is None:
        from azure.cosmos import CosmosClient

        db = CosmosClient.from_connection_string(os.environ["COSMOS_CONNECTION_STRING"]) \
            .get_database_client(os.environ.get("COSMOS_DB_NAME", "crowddetector"))
        _containers = (db.get_container_client(os.environ.get("STORES_CONTAINER", "stores")),
                       db.get_container_client(os.environ.get("READINGS_CONTAINER", "readings")))
    return _containers


def load_stores() -> list[dict]:
    stores, _ = _cosmos()
    return list(stores.query_items("SELECT * FROM c", enable_cross_partition_query=True))


def latest_image_hash(store_id: str) -> str | None:
    """Hash of the last frame we processed for this store (to skip unchanged images)."""
    from azure.cosmos.exceptions import CosmosResourceNotFoundError

    stores, _ = _cosmos()
    try:
        doc = stores.read_item(item=store_id, partition_key=store_id)
    except CosmosResourceNotFoundError:
        return None
    return (doc.get("latest") or {}).get("imageHash")


def save_result(store_id: str, result: dict, frame: dict, captured_at: datetime) -> dict:
    """Write one reading and update the store's latest value. Returns the reading."""
    stores, readings = _cosmos()
    timestamp = captured_at.isoformat(timespec="seconds").replace("+00:00", "Z")

    reading = {
        "id": f"{store_id}-{int(captured_at.timestamp() * 1000)}",
        "storeId": store_id,
        "level": result["level"],
        "capacityPct": result["capacityPct"],
        "timestamp": timestamp,
        "source": "camera",
        "vehicleCount": result.get("vehicleCount"),
        "peopleCount": result.get("peopleCount"),
        "labels": result.get("labels", []),
        "reason": result.get("reason"),
        "method": result.get("method"),
        "model": result.get("model"),
        "imageBlob": frame.get("imageBlob"),
    }
    readings.upsert_item(reading)

    latest = {
        "level": result["level"],
        "capacityPct": result["capacityPct"],
        "status": "ok",
        "updatedAt": timestamp,
        "vehicleCount": result.get("vehicleCount"),
        "peopleCount": result.get("peopleCount"),
        "labels": result.get("labels", []),
        "imageBlob": frame.get("imageBlob"),
        "imageUrl": frame.get("imageUrl"),
        "imageHash": frame.get("imageHash"),
    }
    stores.patch_item(item=store_id, partition_key=store_id,
                      patch_operations=[{"op": "set", "path": "/latest", "value": latest}])
    return reading


def mark_stale(store_id: str, error: str, when: datetime) -> None:
    """Keep the last value but flag it stale when a camera or the model fails."""
    stores, _ = _cosmos()
    stores.patch_item(item=store_id, partition_key=store_id, patch_operations=[
        {"op": "set", "path": "/latest/status", "value": "stale"},
        {"op": "set", "path": "/latest/lastError", "value": error[:200]},
        {"op": "set", "path": "/latest/lastErrorAt",
         "value": when.isoformat(timespec="seconds").replace("+00:00", "Z")},
    ])
