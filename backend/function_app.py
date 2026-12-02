import json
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

# Inside your @app.schedule(...) timer function, after fetching stores:
for store in stores:
    store_id = store["id"]  # or store.get("store_id")
    frame_path = Path(f"/tmp/camera_{store_id}.jpg")
    try:
        # Replace this placeholder with your real OpenAI / Vision classification call
        crowd_level = "average"
        crowd_percent = map_crowd_to_percent(crowd_level)
        # Build payload with crowd_percent and upsert into Cosmos DB
    finally:
        cleanup_temp_image(frame_path)