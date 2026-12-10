"""Trigger functions for the crowd capture pipeline (owner: Daanial).

1. capture_timer  - timer trigger, fires every minute (as the professor asked) and runs
                    crowd.pipeline.capture_all(): grab each camera frame, upload it to
                    Blob Storage, send it to the Azure OpenAI vision model, validate
                    the JSON and save the result to Cosmos DB.

2. capture_now    - HTTP trigger for testing and demos: GET /api/capture-now
                    ?storeId=national-harbor  -> only that store
                    ?dryRun=true             -> classify but don't upload or save
                    Needs the function key when deployed (?code=...).

Turn the timer down or off without redeploying (Function App -> Environment variables):
  CAPTURE_ENABLED=false        pause the timer completely
  CAPTURE_EVERY_MINUTES=5      only capture every 5th minute (saves OpenAI cost)
"""
import json
import logging
import os

import azure.functions as func

from crowd.pipeline import capture_all

bp = func.Blueprint()


def _should_run(minute: int) -> bool:
    if os.environ.get("CAPTURE_ENABLED", "true").lower() != "true":
        return False
    try:
        every = max(1, int(os.environ.get("CAPTURE_EVERY_MINUTES", "1")))
    except ValueError:
        every = 1
    return minute % every == 0


# "0 */1 * * * *" = second 0 of every minute (6-field NCRONTAB, UTC).
@bp.schedule(schedule="0 */1 * * * *", arg_name="timer", run_on_startup=False, use_monitor=True)
def capture_timer(timer: func.TimerRequest) -> None:
    from datetime import datetime, timezone

    if timer.past_due:
        logging.info("Capture timer is running late")
    if not _should_run(datetime.now(timezone.utc).minute):
        return
    summaries = capture_all()
    ok = sum(1 for s in summaries if s["status"] == "ok")
    logging.info("Capture run finished: %d ok, %d total", ok, len(summaries))


@bp.route(route="capture-now", methods=["GET", "POST"], auth_level=func.AuthLevel.FUNCTION)
def capture_now(req: func.HttpRequest) -> func.HttpResponse:
    dry_run = req.params.get("dryRun", "false").lower() == "true"
    summaries = capture_all(save=not dry_run, only_store=req.params.get("storeId"))
    if not summaries:
        return func.HttpResponse(json.dumps({"error": "Unknown storeId"}), status_code=404,
                                 mimetype="application/json")
    return func.HttpResponse(json.dumps(summaries, default=str), mimetype="application/json")
