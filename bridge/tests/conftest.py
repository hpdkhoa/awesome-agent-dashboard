import os
import tempfile

from agent_bridge.config import use_temp_dir

if said := use_temp_dir():  # TEMP_DIR (.env): pytest's own folders and the tests' go there too
    print(said)

# every test keeps the bridge's own files in a scratch folder, never in the owner's real one
os.environ.setdefault("AAD_DATA_DIR", tempfile.mkdtemp(prefix="aad-test-"))
