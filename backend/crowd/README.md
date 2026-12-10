# Crowd capture pipeline (owner: Daanial)

## What runs
**`capture_timer`** (timer trigger, every minute) runs `crowd.pipeline.capture_all()`. For each camera in `cameras.py`, it:
1. Downloads the camera's current JPG (`snapshot.py`).
2. Uploads it to Blob Storage, at `camera-frames/<storeId>/<time>.jpg` (`storage.py`).
3. Sends the image plus a prompt to the Azure OpenAI vision deployment and validates the JSON it returns (`prompt.py`, `classifier.py`).
4. Saves a reading to Cosmos DB `readings` and updates `stores.latest`, which the website shows (`db.py`).

**`capture_now`** (HTTP trigger) runs the same steps on demand, for testing and demos:
- `/api/capture-now?storeId=national-harbor` captures one store.
- `&dryRun=true` classifies only, without uploading or saving.
- When deployed, it needs the function key (`&code=...`).

## Built-in safety
- **One broken camera doesn't stop the others.** A store whose capture fails keeps its last value and gets `latest.status = "stale"`.
- **Unchanged images are skipped.** If the camera image is identical to the last one, the store is skipped, so there's no extra OpenAI call or upload.
- **Frozen cameras are detected.** If a camera's `Last-Modified` time is more than 15 minutes old, that store is marked stale.
- **The model's reply is validated.** The level must be small, medium, or large, `capacityPct` must be 0–100, and counts must be integers, with at most 5 labels. "average" is accepted and saved as "medium" to match the website.

## What gets saved
- **`stores.latest`:** `level`, `capacityPct`, `status`, `updatedAt`, `vehicleCount`, `peopleCount`, `labels`, `imageBlob`, `imageUrl` (a read-only link that works for 2 hours), and `imageHash`.
- **`readings`:** `id`, `storeId`, `level`, `capacityPct`, `timestamp`, `source: "camera"`, the counts, `labels`, `reason`, `method`, `model`, and `imageBlob`.

## App settings (Function App → Environment variables)
| Setting | Needed | Notes |
|---|---|---|
| `AZURE_OPENAI_ENDPOINT` | yes | Already set. The resource's endpoint. |
| `AZURE_OPENAI_KEY` | yes | Already set. KEY 1 of the same resource. |
| `AZURE_OPENAI_DEPLOYMENT` | yes | The deployment **name**, e.g. `gpt-5.6-luna` or `model-router`. |
| `COSMOS_CONNECTION_STRING` | yes | Already set. |
| `BLOB_CONNECTION_STRING` | yes | Already set. |
| `CAPTURE_ENABLED` | no | Set to `false` to pause the timer without redeploying. |
| `CAPTURE_EVERY_MINUTES` | no | Default `1`. Set to `5` or `10` to cut cost. |
| `STALE_IMAGE_MINUTES` | no | Default `15`. |
| `FRAMES_CONTAINER` | no | Default `camera-frames`. |
| `AZURE_OPENAI_REASONING_EFFORT` | no | For example `low`, only if the model supports it. |
| `USE_COMPUTER_VISION` | no | Set to `true` to also count vehicles with Azure AI Vision. It's off by default because the Free tier allows only 5,000 calls a month. |

## Privacy and cost
- **Delete old frames automatically.** In the Storage account, go to **Data management → Lifecycle management → Add a rule**: delete blobs older than 1 day, filtered to the `camera-frames/` prefix.
- **Every minute with 3 cameras is about 4,300 model calls a day.** Unchanged images are skipped, but check **Cost Management** after the first day. Outside the demo, set `CAPTURE_EVERY_MINUTES=10`, or `CAPTURE_ENABLED=false`.
