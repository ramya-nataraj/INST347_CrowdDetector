import json
import logging
import azure.functions as func
from best_time import bp as best_time_bp  # Daanial: import best-time endpoint
from cosmos_store import fetch_stores, get_cosmos_container, upsert_crowd_result
from pathlib import Path
from pipeline_helpers import cleanup_temp_image, map_crowd_to_percent


app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)
app.register_functions(best_time_bp)  # Daanial: register best-time endpoint

stores = [
    {"id": "1", "name": "Target", "location": "College Park, MD", "max_capacity": 300, "current_count": 246, "crowd_level": "large"},
    {"id": "2", "name": "Best Buy", "location": "Greenbelt, MD", "max_capacity": 200, "current_count": 60, "crowd_level": "small"},
    {"id": "3", "name": "Walmart", "location": "Laurel, MD", "max_capacity": 400, "current_count": 210, "crowd_level": "average"},
]

@app.route(route="stores")
def get_stores(req: func.HttpRequest) -> func.HttpResponse:
    name = req.params.get("name")
    results = stores
    if name:
        results = [s for s in stores if name.lower() in s["name"].lower()]

    for s in results:
        s["occupancy_percent"] = round(s["current_count"] / s["max_capacity"] * 100)

    return func.HttpResponse(json.dumps(results), mimetype="application/json")

@app.schedule(schedule="0 0 * * * *", arg_name="myTimer", run_on_startup=False, use_monitor=False)
def crowd_detection_timer(myTimer: func.TimerRequest) -> None:
    if myTimer.past_due:
        logging.info("The timer is past due!")

    stores = []  # Replace with your store list or Cosmos DB query
    for store in stores:
        store_id = store["id"]  # or store.get("store_id")
        frame_path = Path(f"/tmp/camera_{store_id}.jpg")
        try:
            # 1. Download camera snapshot to frame_path and run crowd classification
            crowd_level = "average"  # Replace with your OpenAI / Vision classification result
            crowd_percent = map_crowd_to_percent(crowd_level)
            # 2. Build payload with crowd_percent and upsert into Cosmos DB
        finally:
            cleanup_temp_image(frame_path)

@app.route(route="stores/{id}/best-times", methods=["GET"])
def get_store_best_times(req: func.HttpRequest) -> func.HttpResponse:
    store_id = req.route_params.get("id")
    if not store_id:
        return func.HttpResponse(
            json.dumps({"error": "Missing store id"}),
            status_code=400,
            mimetype="application/json",
        )

    # Replace with Cosmos DB lookup / crowd-percentage aggregation for store_id
    payload = {
        "store_id": store_id,
        "best_times": ["09:00", "10:00", "20:00"],
        "status": "ok",
    }
    return func.HttpResponse(
        json.dumps(payload),
        status_code=200,
        mimetype="application/json",
    )