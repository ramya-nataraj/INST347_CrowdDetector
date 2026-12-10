"""Send a camera frame to the Azure OpenAI vision model and validate the answer.

Main path (what the professor asked for): image + prompt -> Azure OpenAI
vision deployment (gpt-5.6-luna, model-router, or any vision-capable model)
-> JSON -> validated result.

Optional: if USE_COMPUTER_VISION=true, Azure AI Vision first counts vehicles
and that count is passed to the model as a hint. It's off by default because
the Free (F0) Vision tier allows 5,000 calls a month, which a once-a-minute
timer on 3 cameras would use up in about a day.

If OpenAI fails and Computer Vision is on, a simple count-based rule is used
so the store still gets a reading.

App settings:
  AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_KEY, AZURE_OPENAI_DEPLOYMENT  (required)
  AZURE_OPENAI_REASONING_EFFORT   optional, e.g. "low" (only for models that support it)
  USE_COMPUTER_VISION             optional, "true" to also call Azure AI Vision
  AZURE_VISION_ENDPOINT, AZURE_VISION_KEY  (only if USE_COMPUTER_VISION=true)
"""
import json
import logging
import os

import requests

from .prompt import SYSTEM_PROMPT, build_user_content

LEVELS = ("small", "medium", "large")
LEVEL_ALIASES = {"average": "medium", "moderate": "medium", "low": "small", "high": "large"}
# Team capacity mapping (same as backend/pipeline_helpers.py -> map_crowd_to_percent).
LEVEL_TO_PCT = {"small": 25, "medium": 55, "large": 90}

VEHICLE_LABELS = {"vehicle", "land vehicle", "car", "truck", "bus", "van",
                  "taxi", "motorcycle", "suv", "pickup truck"}


class ClassificationError(Exception):
    """Raised when no usable crowd estimate could be produced."""


# ---------- validation ----------

def _to_int(value, default=None, low=0, high=None):
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    number = max(low, number)
    return min(high, number) if high is not None else number


def level_from_pct(pct: int) -> str:
    if pct < 40:
        return "small"
    if pct < 75:
        return "medium"
    return "large"


def parse_model_reply(raw: str) -> dict:
    """Validate and clean the model's JSON. Raises ClassificationError if unusable."""
    if not raw:
        raise ClassificationError("Model returned an empty reply")
    text = raw.strip()
    if text.startswith("```"):  # tolerate ```json fences
        text = text.strip("`")
        text = text[text.find("{"):]
    try:
        data = json.loads(text[text.find("{"): text.rfind("}") + 1])
    except (ValueError, TypeError) as exc:
        raise ClassificationError(f"Model reply was not JSON: {raw[:200]!r}") from exc

    level = str(data.get("level", "")).strip().lower()
    level = LEVEL_ALIASES.get(level, level)
    pct = _to_int(data.get("capacityPct"), high=100)

    if level not in LEVELS and pct is None:
        raise ClassificationError(f"Model gave no usable level or capacityPct: {data}")
    if level not in LEVELS:
        level = level_from_pct(pct)
    if pct is None:
        pct = LEVEL_TO_PCT[level]

    labels = data.get("labels") or []
    if not isinstance(labels, list):
        labels = [labels]
    labels = [str(label).strip()[:40] for label in labels if str(label).strip()][:5]

    return {
        "level": level,
        "capacityPct": pct,
        "vehicleCount": _to_int(data.get("vehicleCount")),
        "peopleCount": _to_int(data.get("peopleCount")),
        "labels": labels,
        "reason": str(data.get("reason", "")).strip()[:200],
    }


# ---------- Azure OpenAI ----------

def openai_is_configured() -> bool:
    return all(os.environ.get(name) for name in
               ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_KEY", "AZURE_OPENAI_DEPLOYMENT"))


def _openai_client():
    from openai import OpenAI

    # The v1 API works for any Azure OpenAI / Foundry resource and doesn't need an api-version.
    endpoint = os.environ["AZURE_OPENAI_ENDPOINT"].rstrip("/")
    if not endpoint.endswith("/openai/v1"):
        endpoint += "/openai/v1"
    return OpenAI(base_url=endpoint + "/", api_key=os.environ["AZURE_OPENAI_KEY"], timeout=60)


def classify_with_openai(image_bytes: bytes, store_name: str | None = None,
                         detector_vehicle_count: int | None = None) -> dict:
    """Send the image + prompt to the vision deployment and return the validated result."""
    options = {}
    effort = os.environ.get("AZURE_OPENAI_REASONING_EFFORT")
    if effort:
        options["reasoning_effort"] = effort

    response = _openai_client().chat.completions.create(
        model=os.environ["AZURE_OPENAI_DEPLOYMENT"],
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_user_content(image_bytes, store_name, detector_vehicle_count)},
        ],
        response_format={"type": "json_object"},
        # Newer models (gpt-5.x, model-router) use max_completion_tokens, and it also
        # covers any hidden reasoning tokens, so leave room above the ~100-token answer.
        max_completion_tokens=1500,
        **options,
    )
    result = parse_model_reply(response.choices[0].message.content)
    result["model"] = getattr(response, "model", None)  # which model actually answered (useful with model-router)
    return result


# ---------- optional Azure AI Vision ----------

def computer_vision_enabled() -> bool:
    return os.environ.get("USE_COMPUTER_VISION", "false").lower() == "true"


def _labels_of(obj: dict) -> list[str]:
    labels = []
    while obj:
        if obj.get("object"):
            labels.append(obj["object"].lower())
        obj = obj.get("parent")
    return labels


def count_vehicles(image_bytes: bytes) -> int:
    """Count vehicles with Azure AI Vision object detection (v3.2)."""
    endpoint = os.environ["AZURE_VISION_ENDPOINT"].rstrip("/")
    response = requests.post(
        f"{endpoint}/vision/v3.2/detect",
        headers={"Ocp-Apim-Subscription-Key": os.environ["AZURE_VISION_KEY"],
                 "Content-Type": "application/octet-stream"},
        data=image_bytes,
        timeout=30,
    )
    response.raise_for_status()
    objects = response.json().get("objects", [])
    return sum(1 for obj in objects if any(l in VEHICLE_LABELS for l in _labels_of(obj)))


def classify_with_rules(vehicle_count: int, max_vehicles: int) -> dict:
    pct = min(100, round(vehicle_count / max_vehicles * 100)) if max_vehicles > 0 else 0
    return {
        "level": level_from_pct(pct), "capacityPct": pct, "vehicleCount": vehicle_count,
        "peopleCount": None, "labels": [], "model": None,
        "reason": f"{vehicle_count} of about {max_vehicles} vehicles in view (rule-based).",
    }


# ---------- main entry point ----------

def classify_frame(image_bytes: bytes, store_name: str | None = None, max_vehicles: int = 40) -> dict:
    """Return {"level", "capacityPct", "vehicleCount", "peopleCount", "labels", "reason", "method", "model"}."""
    detector_count = None
    if computer_vision_enabled():
        try:
            detector_count = count_vehicles(image_bytes)
        except Exception as exc:  # Vision is only a helper; keep going without it
            logging.warning("Computer Vision failed for %s: %s", store_name, exc)

    if openai_is_configured():
        try:
            result = classify_with_openai(image_bytes, store_name, detector_count)
            result["method"] = "openai"
            return result
        except Exception as exc:
            logging.warning("OpenAI classification failed for %s: %s", store_name, exc)
            if detector_count is None:
                raise ClassificationError(f"OpenAI failed: {exc}") from exc

    if detector_count is not None:
        result = classify_with_rules(detector_count, max_vehicles)
        result["method"] = "rules"
        return result

    raise ClassificationError("Azure OpenAI is not configured (AZURE_OPENAI_ENDPOINT / _KEY / _DEPLOYMENT)")
