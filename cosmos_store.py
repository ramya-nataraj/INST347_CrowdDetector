import logging
import os
from datetime import datetime, timezone
from typing import Any
from azure.cosmos import CosmosClient


def get_cosmos_container(database_name: str, container_name: str):
    """
    Create a Cosmos DB container client using endpoint and key from environment variables.
    """
    endpoint = os.environ.get("COSMOS_ENDPOINT")
    key = os.environ.get("COSMOS_KEY")

    if not endpoint or not key:
        raise EnvironmentError("COSMOS_ENDPOINT and COSMOS_KEY must be set in environment variables.")

    client = CosmosClient(endpoint, credential=key)
    database = client.get_database_client(database_name)
    return database.get_container_client(container_name)


def fetch_stores(container) -> list[dict[str, Any]]:
    """
    Query Cosmos DB for store/camera items to process in the hourly timer loop.
    """
    query = "SELECT * FROM c"
    items = list(container.query_items(query=query, enable_cross_partition_query=True))
    logging.info(f"Fetched {len(items)} store records from Cosmos DB.")
    return items


def upsert_crowd_result(
    container,
    store_id: str,
    crowd_level: str,
    capacity_pct: int,
    is_stale: bool = False,
    notes: str | None = None,
) -> dict[str, Any]:
    """
    Build a standardized crowd report document and upsert it into Cosmos DB.
    """
    now_utc = datetime.now(timezone.utc)

    # Use a deterministic or timestamped document ID according to your container schema
    document = {
        "id": f"{store_id}-{int(now_utc.timestamp())}",
        "storeId": store_id,
        "timestamp": now_utc.isoformat(),
        "crowdLevel": crowd_level,
        "capacityPct": capacity_pct,
        "isStale": is_stale,
    }

    if notes:
        document["notes"] = notes

    # upsert_item inserts a new document or replaces one with the same id and partition key
    saved_item = container.upsert_item(document)
    logging.info(
        f"Upserted result for store '{store_id}' -> level={crowd_level}, "
        f"capacity={capacity_pct}%, isStale={is_stale}"
    )
    return saved_item