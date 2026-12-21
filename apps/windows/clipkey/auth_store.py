import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional

from clipkey.config import SESSION_PATH, SETTINGS_PATH, ensure_dirs

try:
    import win32crypt
    HAS_DPAPI = True
except ImportError:
    HAS_DPAPI = False


@dataclass
class StoredSession:
    access_token: str
    refresh_token: str
    user_id: str
    username: str
    remember_me: bool = True
    device_id: Optional[str] = None


def _protect_bytes(raw: bytes) -> bytes:
    if HAS_DPAPI:
        return win32crypt.CryptProtectData(raw, "ClipKeySession", None, None, None, 0)
    return raw


def _unprotect_bytes(enc: bytes) -> bytes:
    if HAS_DPAPI:
        _, dec = win32crypt.CryptUnprotectData(enc, None, None, None, 0)
        return dec
    return enc


def save_session(session: StoredSession, path: Path = SESSION_PATH) -> None:
    ensure_dirs()
    if not session.remember_me:
        clear_session(path)
        return
    payload = json.dumps(asdict(session)).encode("utf-8")
    path.write_bytes(_protect_bytes(payload))


def load_session(path: Path = SESSION_PATH) -> Optional[StoredSession]:
    if not path.exists():
        return None
    try:
        raw = _unprotect_bytes(path.read_bytes())
        data = json.loads(raw.decode("utf-8"))
        return StoredSession(**data)
    except Exception:
        return None


def clear_session(path: Path = SESSION_PATH) -> None:
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass


def load_settings(path: Path = SETTINGS_PATH) -> dict:
    defaults = {
        "listener_enabled": True,
        "trigger_mode": "auto",  # "auto" | "prefix"
        "trigger_prefix": ";",
        "auto_paste": True,
    }
    if not path.exists():
        return defaults
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        defaults.update(loaded)
    except Exception:
        pass
    return defaults


def save_settings(settings: dict, path: Path = SETTINGS_PATH) -> None:
    ensure_dirs()
    path.write_text(json.dumps(settings, indent=2), encoding="utf-8")
