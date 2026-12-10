"""
Crowd Detector API

Endpoints (all return JSON in the same shape as data/mock-data.json, so the
frontend's data.js works unchanged once USE_MOCK is set to false):

  GET /api/stores                 -> list of stores
  GET /api/stores/{id}            -> one store (404 if not found)
  GET /api/stores/{id}/history    -> past readings for one store, oldest first

Data source:
  - If COSMOS_CONNECTION_STRING is set (Function App settings or
    local.settings.json), data comes from Cosmos DB:
        database  "crowddetector"  (override with COSMOS_DB_NAME)
        container "stores"         (override with STORES_CONTAINER)   partition key /id
        container "readings"       (override with READINGS_CONTAINER) partition key /storeId
    These names match Melat's scripts/seed-cosmos.js.
  - If it is NOT set, the API serves data/mock-data.json so it can be tested
    locally before Cosmos is ready.

Stale data:
  If a store's latest reading is older than STALE_AFTER_MINUTES (default 120),
  or the timer marked it as failed, latest.status is returned as "stale".
"""

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

import azure.functions as func
from best_time import bp as best_time_bp  # Ramya/Daanial: best-time endpoint
from capture_function import bp as capture_bp
from pipeline_helpers import cleanup_temp_image, map_crowd_to_percent  # Ramya: AI pipeline

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)
app.register_functions(best_time_bp)
app.register_functions(capture_bp)

# ---------- settings ----------
COSMOS_CONN = os.environ.get("COSMOS_CONNECTION_STRING")
DB_NAME = os.environ.get("COSMOS_DB_NAME", "crowddetector")
STORES_CONTAINER = os.environ.get("STORES_CONTAINER", "stores")
READINGS_CONTAINER = os.environ.get("READINGS_CONTAINER", "readings")
STALE_AFTER_MINUTES = int(os.environ.get("STALE_AFTER_MINUTES", "120"))
HISTORY_LIMIT = int(os.environ.get("HISTORY_LIMIT", "168"))  # one week of hourly readings

# Fields the frontend uses. Cosmos adds its own (_rid, _etag, ...) which we strip.
STORE_FIELDS = ["id", "name", "address", "lat", "lng", "maxCapacity",
                "deals", "hours", "photoUrl", "latest"]
READING_FIELDS = ["id", "storeId", "level", "capacityPct", "timestamp"]


# ---------- data access ----------
_containers = None


def _cosmos():
    """Connect to Cosmos once and reuse the connection."""
    global _containers
    if _containers is None:
        from azure.cosmos import CosmosClient
        db = CosmosClient.from_connection_string(COSMOS_CONN).get_database_client(DB_NAME)
        _containers = (db.get_container_client(STORES_CONTAINER),
                       db.get_container_client(READINGS_CONTAINER))
    return _containers


def _mock():
    """Local fallback: read the same mock file the frontend uses."""
    for path in (Path(__file__).parent / "mock-data.json",
                 Path(__file__).parent.parent / "data" / "mock-data.json"):
        if path.exists():
            return json.loads(path.read_text())
    raise FileNotFoundError("mock-data.json not found and COSMOS_CONNECTION_STRING not set")


def load_stores():
    if COSMOS_CONN:
        stores_c, _ = _cosmos()
        return list(stores_c.query_items("SELECT * FROM c", enable_cross_partition_query=True))
    return _mock()["stores"]


def load_store(store_id):
    if COSMOS_CONN:
        from azure.cosmos.exceptions import CosmosResourceNotFoundError
        stores_c, _ = _cosmos()
        try:
            return stores_c.read_item(item=store_id, partition_key=store_id)
        except CosmosResourceNotFoundError:
            return None
    return next((s for s in _mock()["stores"] if s["id"] == store_id), None)


def load_history(store_id):
    if COSMOS_CONN:
        _, readings_c = _cosmos()
        items = readings_c.query_items(
            "SELECT TOP @n * FROM c WHERE c.storeId = @id ORDER BY c.timestamp DESC",
            parameters=[{"name": "@n", "value": HISTORY_LIMIT},
                        {"name": "@id", "value": store_id}],
            partition_key=store_id,
        )
        return list(reversed(list(items)))  # oldest first, for charts
    readings = [r for r in _mock()["readings"] if r["storeId"] == store_id]
    return sorted(readings, key=lambda r: r["timestamp"])[-HISTORY_LIMIT:]


# ---------- shaping ----------
def _is_stale(updated_at):
    if not updated_at:
        return True
    try:
        t = datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
    except ValueError:
        return True
    age_min = (datetime.now(timezone.utc) - t).total_seconds() / 60
    return age_min > STALE_AFTER_MINUTES


def shape_store(doc):
    store = {k: doc.get(k) for k in STORE_FIELDS}
    latest = dict(doc.get("latest") or {})
    if not latest:
        # No reading yet: frontend shows grey "unavailable"
        latest = {"level": None, "capacityPct": None, "status": "unavailable", "updatedAt": None}
    elif latest.get("status") != "error" and _is_stale(latest.get("updatedAt")):
        latest["status"] = "stale"
    store["latest"] = latest
    return store


def shape_reading(doc):
    return {k: doc.get(k) for k in READING_FIELDS}


def ok(body):
    return func.HttpResponse(json.dumps(body), mimetype="application/json")


def error(status, message):
    return func.HttpResponse(json.dumps({"error": message}), status_code=status,
                             mimetype="application/json")


# ---------- endpoints ----------
@app.route(route="stores", methods=["GET"])
def get_stores(req: func.HttpRequest) -> func.HttpResponse:
    """GET /api/stores  (optional ?name=ritchie to search)"""
    try:
        stores = [shape_store(s) for s in load_stores()]
    except Exception:
        logging.exception("Failed to load stores")
        return error(500, "Could not load stores")
    name = req.params.get("name")
    if name:
        stores = [s for s in stores if name.lower() in (s["name"] or "").lower()]
    return ok(stores)


@app.route(route="stores/{id}", methods=["GET"])
def get_store(req: func.HttpRequest) -> func.HttpResponse:
    """GET /api/stores/{id}"""
    store_id = req.route_params.get("id")
    try:
        doc = load_store(store_id)
    except Exception:
        logging.exception("Failed to load store %s", store_id)
        return error(500, "Could not load store")
    if doc is None:
        return error(404, "Store not found")
    return ok(shape_store(doc))


@app.route(route="stores/{id}/history", methods=["GET"])
def get_history(req: func.HttpRequest) -> func.HttpResponse:
    """GET /api/stores/{id}/history"""
    store_id = req.route_params.get("id")
    try:
        if load_store(store_id) is None:
            return error(404, "Store not found")
        readings = [shape_reading(r) for r in load_history(store_id)]
    except Exception:
        logging.exception("Failed to load history for %s", store_id)
        return error(500, "History unavailable")
    return ok(readings)


# ---------- AI pipeline timer (Ramya) ----------
@app.schedule(schedule="0 0 * * * *", arg_name="myTimer", run_on_startup=False, use_monitor=False)
def crowd_detection_timer(myTimer: func.TimerRequest) -> None:
    if myTimer.past_due:
        logging.info("The timer is past due!")

    stores = []  # TODO: replace with load_stores() once the pipeline is ready
    for store in stores:
        store_id = store["id"]
        frame_path = Path(f"/tmp/camera_{store_id}.jpg")
        try:
            # 1. Download camera snapshot to frame_path and run crowd classification
            crowd_level = "average"  # TODO: replace with OpenAI / Vision classification result
            crowd_percent = map_crowd_to_percent(crowd_level)
            # 2. Build payload with crowd_percent and upsert into Cosmos DB
        finally:
            cleanup_temp_image(frame_path)
