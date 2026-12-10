from pathlib import Path
from pipeline_helpers import cleanup_temp_image, map_crowd_to_percent

assert map_crowd_to_percent("small") == 25
assert map_crowd_to_percent("average") == 55
assert map_crowd_to_percent("large") == 90

dummy_file = Path("/tmp/test_crowd_frame.jpg")
dummy_file.write_bytes(b"fake-image-bytes")
assert cleanup_temp_image(dummy_file) is True
assert not dummy_file.exists()
print("Local helper checks passed.")