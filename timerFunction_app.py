import base64
from datetime import datetime, timezone
import logging
import os
import subprocess
import tempfile
import azure.functions as func
from azure.cosmos import CosmosClient
from openai import AzureOpenAI

app = func.FunctionApp()

COSMOS_ENDPOINT = os.environ.get("COSMOS_ENDPOINT")
COSMOS_KEY = os.environ.get("COSMOS_KEY")
AZURE_OPENAI_API_KEY = os.environ.get("AZURE_OPENAI_API_KEY")
AZURE_OPENAI_ENDPOINT = os.environ.get("AZURE_OPENAI_ENDPOINT")
AZURE_OPENAI_DEPLOYMENT = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "gpt-4o")
AZURE_OPENAI_API_VERSION = os.environ.get("AZURE_OPENAI_API_VERSION", "2024-02-01")

DATABASE_NAME = "cosmosdb-crowddetector"
CONTAINER_NAME = "cameras"
RESULTS_CONTAINER_NAME = "crowdReports"

VALID_CROWD_LEVELS = {"small", "medium", "large"}


def normalize_crowd_level(raw_label: str) -> str:
    cleaned = raw_label.strip().lower().rstrip(".")
    if cleaned == "average":
        return "medium"
    if cleaned in VALID_CROWD_LEVELS:
        return cleaned
    return "unknown"


@app.schedule(schedule="0 0 * * * *", arg_name="timer", run_on_startup=False, use_monitor=False)
def crowd_detector_timer(timer: func.TimerRequest) -> None:
    logging.info("Hourly holiday shopping crowd detector timer triggered.")

    if not all([COSMOS_ENDPOINT, COSMOS_KEY, AZURE_OPENAI_API_KEY, AZURE_OPENAI_ENDPOINT]):
        logging.error("Missing required Cosmos DB or Azure OpenAI environment variables.")
        return

    try:
        cosmos_client = CosmosClient(COSMOS_ENDPOINT, credential=COSMOS_KEY)
        database = cosmos_client.get_database_client(DATABASE_NAME)
        cameras_container = database.get_container_client(CONTAINER_NAME)
        results_container = database.get_container_client(RESULTS_CONTAINER_NAME)

        openai_client = AzureOpenAI(
            api_key=AZURE_OPENAI_API_KEY,
            api_version=AZURE_OPENAI_API_VERSION,
            azure_endpoint=AZURE_OPENAI_ENDPOINT,
        )

        query = "SELECT c.id, c.name, c.streamUrl FROM c"
        cameras = list(
            cameras_container.query_items(query=query, enable_cross_partition_query=True)
        )
        logging.info("Found %d cameras to process.", len(cameras))

        for camera in cameras:
            camera_id = camera.get("id")
            stream_url = camera.get("streamUrl")
            if not camera_id or not stream_url:
                logging.warning("Skipping camera with missing id or streamUrl: %s", camera)
                continue

            logging.info("Processing camera %s: %s", camera_id, stream_url)
            temp_frame_path = os.path.join(tempfile.gettempdir(), f"frame_{camera_id}.jpg")

            try:
                ffmpeg_command = [
                    "ffmpeg",
                    "-y",
                    "-i",
                    stream_url,
                    "-vframes",
                    "1",
                    "-q:v",
                    "2",
                    temp_frame_path,
                ]
                subprocess.run(
                    ffmpeg_command,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=15,
                    check=True,
                )

                if not os.path.exists(temp_frame_path):
                    logging.warning("FFmpeg failed to generate frame for camera %s", camera_id)
                    continue

                with open(temp_frame_path, "rb") as image_file:
                    encoded_image = base64.b64encode(image_file.read()).decode("utf-8")

                response = openai_client.chat.completions.create(
                    model=AZURE_OPENAI_DEPLOYMENT,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "You are a retail crowd analysis expert. Classify the crowd "
                                "density in the image strictly as one word: small, medium, or large."
                            ),
                        },
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "text",
                                    "text": "Classify the crowd density in this frame as small, medium, or large.",
                                },
                                {
                                    "type": "image_url",
                                    "image_url": {"url": f"data:image/jpeg;base64,{encoded_image}"},
                                },
                            ],
                        },
                    ],
                    max_tokens=10,
                )

                raw_classification = (response.choices[0].message.content or "").strip().lower()
                classification = normalize_crowd_level(raw_classification)
                logging.info(
                    "Camera %s raw='%s' -> normalized='%s'",
                    camera_id,
                    raw_classification,
                    classification,
                )

                now_utc = datetime.now(timezone.utc)
                report_doc = {
                    "id": f"{camera_id}-{int(now_utc.timestamp())}",
                    "cameraId": camera_id,
                    "timestamp": now_utc.isoformat(),
                    "crowdLevel": classification,
                }

                results_container.upsert_item(report_doc)
                logging.info("Successfully saved report for camera %s to Cosmos DB.", camera_id)

            except subprocess.TimeoutExpired:
                logging.error("FFmpeg timed out capturing frame for camera %s", camera_id)
            except subprocess.CalledProcessError as ff_err:
                logging.error("FFmpeg failed for camera %s: %s", camera_id, ff_err)
            except Exception as cam_error:
                logging.error("Error processing camera %s: %s", camera_id, cam_error)
            finally:
                if os.path.exists(temp_frame_path):
                    os.remove(temp_frame_path)

    except Exception as e:
        logging.error("Error running crowd detector pipeline: %s", e)