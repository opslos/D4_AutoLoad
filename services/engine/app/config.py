from pathlib import Path

ENGINE_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = ENGINE_ROOT.parent.parent
GAMEDATA_DIR = REPO_ROOT / "packages" / "gamedata"
DATA_DIR = ENGINE_ROOT / "data"
DB_PATH = DATA_DIR / "d4_autocraft.sqlite3"
DEBUG_CAPTURE_DIR = DATA_DIR / "debug_captures"

# Low CPU & Memory Guardrails
OCR_INTRA_THREADS = 3
OCR_INTER_THREADS = 1
OCR_IDLE_UNLOAD_SECONDS = 300  # Auto-unload ONNX model after 5 min idle to free ~100MB RAM
MAX_TOOLTIP_WIDTH = 720
MAX_TOOLTIP_HEIGHT = 1280

D2CORE_TCB_URL = "https://tcb-api.tencentcloudapi.com/web?env=diablocore-4gkv4qjs9c6a0b40"
D2CORE_ENV = "diablocore-4gkv4qjs9c6a0b40"
D2CORE_CDN_BASE = "https://cloudstorage.d2core.com/data/d4"
D2CORE_VERSIONS = {
    "prod": "74415",
    "ptr": "74145",
}

DATA_DIR.mkdir(parents=True, exist_ok=True)
GAMEDATA_DIR.mkdir(parents=True, exist_ok=True)
DEBUG_CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
