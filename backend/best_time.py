"""Best times to visit, calculated from real crowd history in Cosmos DB.

  GET /api/stores/{id}/best-times      (the route on our checklist)
  GET /api/best-time?id={id}           (older route, kept so nothing breaks)

Optional query parameters:
  days=7      how many days of history to use (1-30)
  day=today   only count hours the store is open today (default)
  day=all     use every hour that has readings

How it works:
  1. Load the store (for its name and opening hours) and its readings from the
     last `days` days.
  2. Convert each reading's time to local time (America/New_York by default,
     override with the TIMEZONE app setting).
  3. Average capacityPct for each hour of the day (0-23).
  4. Keep only the hours the store is open, then return the 3 quietest and 3
     busiest hours, plus the full hourly list for charts.
"""
import json
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import azure.functions as func

bp = func.Blueprint(http_auth_level=func.AuthLevel.ANONYMOUS)

DEFAULT_DAYS = 7
MAX_READINGS = 10000
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


# ---------- helpers (no Azure needed, easy to test) ----------

def local_zone() -> ZoneInfo:
    return ZoneInfo(os.environ.get("TIMEZONE", "America/New_York"))


def format_hour(hour: int) -> str:
    """Turn 13 into '1:00 PM'."""
    suffix = "AM" if hour < 12 else "PM"
    return f"{hour % 12 or 12}:00 {suffix}"


def parse_timestamp(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def open_hours(hours_text: str | None) -> set[int] | None:
    """'8:00-22:00' -> {8, 9, ..., 21}. Returns None if unknown, empty set if closed."""
    if not hours_text:
        return None
    text = str(hours_text).strip().lower()
    if text in ("closed", "none", ""):
        return set()
    try:
        start, end = (part.strip() for part in text.split("-"))
        open_h, open_m = (int(x) for x in start.split(":"))
        close_h, close_m = (int(x) for x in end.split(":"))
    except ValueError:
        return None
    if close_m > 0:
        close_h += 1  # e.g. closes 21:30 -> the 9 PM hour still counts
    if close_h > open_h:
        return set(range(open_h, min(close_h, 24)))
    return set(range(open_h, 24)) | set(range(0, close_h))  # open past midnight


def hourly_averages(readings: list[dict], zone: ZoneInfo) -> dict[int, dict]:
    """Average capacityPct by local hour of day."""
    totals = defaultdict(lambda: [0.0, 0])
    for reading in readings:
        when = parse_timestamp(reading.get("timestamp"))
        pct = reading.get("capacityPct")
        if when is None or not isinstance(pct, (int, float)):
            continue
        hour = when.astimezone(zone).hour
        totals[hour][0] += pct
        totals[hour][1] += 1
    return {hour: {"hour": hour, "time": format_hour(hour),
                   "avgCapacityPct": round(total / count), "readings": count}
            for hour, (total, count) in totals.items()}


def best_times(store: dict, readings: list[dict], day: str = "today",
               now: datetime | None = None, zone: ZoneInfo | None = None) -> dict:
    """Build the response body from a store document and its readings."""
    zone = zone or local_zone()
    now = (now or datetime.now(timezone.utc)).astimezone(zone)
    by_hour = hourly_averages(readings, zone)

    allowed = None
    if day != "all":
        weekday = WEEKDAYS[now.weekday()]
        allowed = open_hours((store.get("hours") or {}).get(weekday))
    hours = [by_hour[h] for h in sorted(by_hour) if allowed is None or h in allowed]

    body = {
        "storeId": store.get("id"),
        "name": store.get("name"),
        "timezone": str(zone),
        "basedOnReadings": sum(h["readings"] for h in hours),
        "bestTime": None,
        "quietestTimes": [],
        "busiestTimes": [],
        "hourly": hours,
    }
    if allowed == set():
        body["message"] = "Store is closed today."
        return body
    if not hours:
        body["message"] = "Not enough crowd history yet."
        return body

    by_quiet = sorted(hours, key=lambda h: (h["avgCapacityPct"], h["hour"]))
    body["quietestTimes"] = by_quiet[:3]
    body["busiestTimes"] = sorted(hours, key=lambda h: (-h["avgCapacityPct"], h["hour"]))[:3]
    body["bestTime"] = by_quiet[0]["time"]
    return body


# ---------- Cosmos DB ----------

def load_store_and_readings(store_id: str, days: int) -> tuple[dict | None, list[dict]]:
    from azure.cosmos.exceptions import CosmosResourceNotFoundError

    from crowd.db import _cosmos

    stores, readings = _cosmos()
    try:
        store = stores.read_item(item=store_id, partition_key=store_id)
    except CosmosResourceNotFoundError:
        return None, []

    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
    items = readings.query_items(
        "SELECT TOP @n c.capacityPct, c.timestamp FROM c "
        "WHERE c.storeId = @id AND c.timestamp >= @since ORDER BY c.timestamp DESC",
        parameters=[{"name": "@n", "value": MAX_READINGS},
                    {"name": "@id", "value": store_id},
                    {"name": "@since", "value": since}],
        partition_key=store_id,
    )
    return store, list(items)


# ---------- HTTP endpoints ----------

def _json(body: dict, status: int = 200) -> func.HttpResponse:
    return func.HttpResponse(json.dumps(body), status_code=status, mimetype="application/json")


def _respond(req: func.HttpRequest, store_id: str | None) -> func.HttpResponse:
    if not store_id:
        return _json({"error": "Please provide a store id, like /api/stores/queens-chapel/best-times"}, 400)
    try:
        days = max(1, min(30, int(req.params.get("days", DEFAULT_DAYS))))
    except ValueError:
        return _json({"error": "days must be a whole number"}, 400)
    day = req.params.get("day", "today").lower()

    try:
        store, readings = load_store_and_readings(store_id, days)
    except Exception:
        import logging
        logging.exception("Failed to load best times for %s", store_id)
        return _json({"error": "Best times unavailable"}, 500)
    if store is None:
        return _json({"error": "Store not found"}, 404)

    body = best_times(store, readings, day=day)
    body["days"] = days
    return _json(body)


@bp.route(route="stores/{id}/best-times", methods=["GET"])
def store_best_times(req: func.HttpRequest) -> func.HttpResponse:
    """GET /api/stores/{id}/best-times"""
    return _respond(req, req.route_params.get("id"))


@bp.route(route="best-time", methods=["GET"])
def best_time(req: func.HttpRequest) -> func.HttpResponse:
    """GET /api/best-time?id={id}  (older route)"""
    return _respond(req, req.params.get("id"))
