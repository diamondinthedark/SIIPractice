import os
import time
import uuid
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUNS_DIR = PROJECT_ROOT / "runs"
WEIGHTS_DIR = PROJECT_ROOT / "weights"

RUNS_DIR.mkdir(exist_ok=True)
WEIGHTS_DIR.mkdir(exist_ok=True)

def new_request_id() -> str:
    return uuid.uuid4().hex

def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())

def ensure_run_dir(request_id: str) -> Path:
    d = RUNS_DIR / request_id
    d.mkdir(parents=True, exist_ok=True)
    return d

def get_model_path() -> str:
    env = os.getenv("MODEL_PATH")
    if env and Path(env).exists():
        return env
    best = WEIGHTS_DIR / "best.pt"
    if best.exists():
        return str(best)
    return "yolov8n.pt"
