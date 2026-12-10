"""Crowd capture pipeline (owner: Daanial).

Every minute the timer trigger runs pipeline.capture_all(), which for each store:
  1. snapshot   - downloads the camera's current JPG into memory
  2. storage    - uploads the frame to Blob Storage (camera-frames container)
  3. classifier - sends the image + prompt to the Azure OpenAI vision model and validates the JSON
  4. db         - saves a reading to Cosmos DB and updates the store's "latest" value
"""
