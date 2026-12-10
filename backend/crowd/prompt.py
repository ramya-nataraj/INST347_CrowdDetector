"""Prompt sent to the Azure OpenAI vision model with each camera frame.

Our cameras are Prince George's County traffic cameras pointed at roads and
parking lots near shopping areas, so the model rates traffic/parking busyness.
It must answer with JSON only; classifier.parse_model_reply() validates it.
"""
import base64

SYSTEM_PROMPT = """You rate how busy a shopping area is from one traffic-camera image of its roads and parking lots.

Look at how many vehicles are present, how full the parking areas and lanes are, and any visible pedestrians.

Rate busyness as:
- "small":  mostly empty, light traffic, plenty of open parking (under 40% full)
- "medium": moderate traffic, parking partly filled (40% to 74% full)
- "large":  heavy traffic or congestion, parking mostly full (75% or more)

Reply with JSON only, exactly in this shape:
{
  "level": "small" | "medium" | "large",
  "capacityPct": <integer 0-100, how full the visible area is>,
  "vehicleCount": <integer, your best count of visible vehicles>,
  "peopleCount": <integer, your best count of visible people, 0 if none>,
  "labels": [<up to 5 short tags, e.g. "parking lot", "traffic light", "night", "rain">],
  "reason": "<one short sentence>"
}

If the image is unreadable (black, frozen, or no road visible), still reply with that JSON,
use level "small", capacityPct 0, and say why in reason.
Never read out license plates or describe any individual person."""


def build_user_content(image_bytes: bytes, store_name: str | None = None,
                       detector_vehicle_count: int | None = None) -> list[dict]:
    """User message: a short text line plus the image as a low-detail data URL."""
    text = f"Camera at: {store_name}" if store_name else "Camera image:"
    if detector_vehicle_count is not None:
        text += f"\nAn object detector found at least {detector_vehicle_count} vehicles."

    encoded = base64.b64encode(image_bytes).decode("ascii")
    return [
        {"type": "text", "text": text},
        # "low" detail keeps token cost small: the image is analyzed at reduced resolution.
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}", "detail": "low"}},
    ]
