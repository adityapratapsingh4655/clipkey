from pathlib import Path
import os

APP_NAME = "ClipKey"
APP_VERSION = "1.0.0"

SUPABASE_URL = os.environ.get("CLIPKEY_SUPABASE_URL", "https://kuxndnfxupqaduqujgps.supabase.co")
SUPABASE_PUBLISHABLE_KEY = os.environ.get(
    "CLIPKEY_SUPABASE_KEY",
    "sb_publishable_5pej4vhM5fndGCV2Z16THw_2Ms9Jm-7",
)

MAX_CLIP_DURATION_SEC = 10.0
MAX_CLIP_DURATION_MS = 10_000
MAX_UPLOAD_BYTES = 25 * 1024 * 1024

DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME
CACHE_DIR = DATA_DIR / "cache"
DB_PATH = DATA_DIR / "vault.db"
SESSION_PATH = DATA_DIR / "session.dat"
SETTINGS_PATH = DATA_DIR / "settings.json"


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
