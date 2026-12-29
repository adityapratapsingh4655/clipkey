import hashlib
import mimetypes
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import ssl
import certifi
import httpx
try:
    import truststore
except ImportError:
    truststore = None

from clipkey.auth_store import StoredSession
from clipkey.config import CACHE_DIR, SUPABASE_PUBLISHABLE_KEY, SUPABASE_URL, ensure_dirs
from clipkey.local_vault import CachedClip


class AuthError(Exception):
    def __init__(self, message: str, status_code: int = 400, locked_until: Optional[str] = None):
        super().__init__(message)
        self.status_code = status_code
        self.locked_until = locked_until


class SupabaseClient:
    def __init__(self, url: str = SUPABASE_URL, publishable_key: str = SUPABASE_PUBLISHABLE_KEY) -> None:
        self.url = url.rstrip("/")
        self.key = publishable_key
        self.session: Optional[StoredSession] = None
        if truststore is not None:
            ssl_ctx = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        else:
            ssl_ctx = ssl.create_default_context(cafile=certifi.where())
        self._http = httpx.Client(timeout=30.0, verify=ssl_ctx)

    def _base_headers(self, bearer: Optional[str] = None) -> Dict[str, str]:
        headers = {
            "apikey": self.key,
            "Content-Type": "application/json",
        }
        token = bearer or (self.session.access_token if self.session else self.key)
        headers["Authorization"] = f"Bearer {token}"
        return headers

    def check_username_available(self, username: str) -> Dict[str, Any]:
        r = self._http.post(
            f"{self.url}/functions/v1/auth-check-username",
            headers=self._base_headers(self.key),
            json={"username": username},
        )
        return r.json()

    def signup(self, username: str, password: str, email: str = "", remember_me: bool = True) -> StoredSession:
        r = self._http.post(
            f"{self.url}/functions/v1/auth-signup",
            headers=self._base_headers(self.key),
            json={"username": username, "password": password, "email": email},
        )
        data = r.json()
        if r.status_code >= 400 or not data.get("session"):
            raise AuthError(data.get("error", "Sign up failed."), r.status_code)
        sess = data["session"]
        user = data["user"]
        self.session = StoredSession(
            access_token=sess["access_token"],
            refresh_token=sess["refresh_token"],
            user_id=user["id"],
            username=data.get("username", username),
            remember_me=remember_me,
        )
        return self.session

    def login(self, identifier: str, password: str, remember_me: bool = True) -> StoredSession:
        r = self._http.post(
            f"{self.url}/functions/v1/auth-login",
            headers=self._base_headers(self.key),
            json={"identifier": identifier, "password": password},
        )
        data = r.json()
        if r.status_code >= 400 or not data.get("session"):
            raise AuthError(
                data.get("error", "Invalid username or password."),
                r.status_code,
                data.get("locked_until"),
            )
        sess = data["session"]
        user = data["user"]
        self.session = StoredSession(
            access_token=sess["access_token"],
            refresh_token=sess["refresh_token"],
            user_id=user["id"],
            username=data.get("username", identifier),
            remember_me=remember_me,
        )
        return self.session

    def refresh_session(self, stored: StoredSession) -> StoredSession:
        r = self._http.post(
            f"{self.url}/auth/v1/token?grant_type=refresh_token",
            headers={"apikey": self.key, "Content-Type": "application/json"},
            json={"refresh_token": stored.refresh_token},
        )
        if r.status_code >= 400:
            raise AuthError("Saved session expired. Please log in again.", r.status_code)
        data = r.json()
        self.session = StoredSession(
            access_token=data["access_token"],
            refresh_token=data["refresh_token"],
            user_id=data["user"]["id"],
            username=stored.username,
            remember_me=stored.remember_me,
            device_id=stored.device_id,
        )
        return self.session

    def list_mfa_factors(self) -> List[Dict[str, Any]]:
        r = self._http.get(f"{self.url}/auth/v1/user", headers=self._base_headers())
        r.raise_for_status()
        return r.json().get("factors") or []

    def enroll_totp(self) -> Dict[str, Any]:
        r = self._http.post(
            f"{self.url}/auth/v1/factors",
            headers=self._base_headers(),
            json={"factor_type": "totp", "friendly_name": "ClipKey Authenticator"},
        )
        r.raise_for_status()
        return r.json()

    def verify_totp(self, factor_id: str, code: str) -> None:
        ch = self._http.post(
            f"{self.url}/auth/v1/factors/{factor_id}/challenge",
            headers=self._base_headers(),
            json={},
        )
        ch.raise_for_status()
        challenge_id = ch.json()["id"]
        ver = self._http.post(
            f"{self.url}/auth/v1/factors/{factor_id}/verify",
            headers=self._base_headers(),
            json={"challenge_id": challenge_id, "code": code},
        )
        if ver.status_code >= 400:
            raise AuthError(ver.json().get("msg", "Invalid 2FA code."), ver.status_code)
        data = ver.json()
        if data.get("access_token") and self.session:
            self.session.access_token = data["access_token"]
            self.session.refresh_token = data["refresh_token"]

    def unenroll_factor(self, factor_id: str) -> None:
        r = self._http.delete(
            f"{self.url}/auth/v1/factors/{factor_id}",
            headers=self._base_headers(),
        )
        r.raise_for_status()

    def change_password(self, new_password: str) -> None:
        r = self._http.put(
            f"{self.url}/auth/v1/user",
            headers=self._base_headers(),
            json={"password": new_password},
        )
        if r.status_code >= 400:
            raise AuthError(r.json().get("msg", "Failed to update password."), r.status_code)
        if self.session:
            self.log_security_event("password_changed")

    def sign_out(self, global_scope: bool = False) -> None:
        if not self.session:
            return
        scope = "global" if global_scope else "local"
        self.log_security_event("sessions_revoked" if global_scope else "logout")
        try:
            self._http.post(
                f"{self.url}/auth/v1/logout?scope={scope}",
                headers=self._base_headers(),
            )
        except Exception:
            pass
        self.session = None

    def log_security_event(self, event_type: str, metadata: Optional[Dict[str, Any]] = None) -> None:
        if not self.session:
            return
        try:
            self._http.post(
                f"{self.url}/rest/v1/security_events",
                headers=self._base_headers(),
                json={
                    "user_id": self.session.user_id,
                    "event_type": event_type,
                    "user_agent": "ClipKey-Windows/1.0",
                    "metadata": metadata or {},
                },
            )
        except Exception:
            pass

    def fetch_security_events(self, limit: int = 25) -> List[Dict[str, Any]]:
        r = self._http.get(
            f"{self.url}/rest/v1/security_events?select=*&order=created_at.desc&limit={limit}",
            headers=self._base_headers(),
        )
        r.raise_for_status()
        return r.json()

    def upload_storage_file(self, object_path: str, file_path: Path, mime_type: str) -> str:
        headers = {
            "apikey": self.key,
            "Authorization": f"Bearer {self.session.access_token}",
            "Content-Type": mime_type,
            "x-upsert": "true",
        }
        r = self._http.post(
            f"{self.url}/storage/v1/object/clip-media/{object_path}",
            headers=headers,
            content=file_path.read_bytes(),
        )
        if r.status_code >= 400:
            raise RuntimeError(f"Storage upload failed: {r.text}")
        return object_path

    def create_clip(
        self,
        title: str,
        media_type: str,
        keywords: List[str],
        media_file: Optional[Path] = None,
        thumb_file: Optional[Path] = None,
        text_content: Optional[str] = None,
        mime_type: Optional[str] = None,
        duration_ms: Optional[int] = None,
        has_audio: bool = False,
        source_platform: str = "upload",
        source_url: Optional[str] = None,
        trim_start_ms: Optional[int] = None,
        trim_end_ms: Optional[int] = None,
    ) -> str:
        assert self.session is not None
        clip_id = str(uuid.uuid4())
        uid = self.session.user_id

        storage_path = None
        thumbnail_path = None
        file_size = None

        if media_file is not None and media_file.exists():
            ext = media_file.suffix.lstrip(".") or "bin"
            detected_mime = mime_type or mimetypes.guess_type(str(media_file))[0] or "application/octet-stream"
            mime_type = detected_mime
            storage_path = f"{uid}/{clip_id}.{ext}"
            self.upload_storage_file(storage_path, media_file, detected_mime)
            file_size = media_file.stat().st_size

        if thumb_file is not None and thumb_file.exists():
            thumbnail_path = f"{uid}/{clip_id}_thumb.jpg"
            self.upload_storage_file(thumbnail_path, thumb_file, "image/jpeg")

        headers = self._base_headers()
        headers["Prefer"] = "return=representation"
        r = self._http.post(
            f"{self.url}/rest/v1/clips",
            headers=headers,
            json={
                "id": clip_id,
                "user_id": uid,
                "title": title,
                "media_type": media_type,
                "storage_path": storage_path,
                "thumbnail_path": thumbnail_path,
                "text_content": text_content,
                "mime_type": mime_type,
                "duration_ms": duration_ms,
                "has_audio": has_audio,
                "source_platform": source_platform,
                "source_url": source_url,
                "trim_start_ms": trim_start_ms,
                "trim_end_ms": trim_end_ms,
                "file_size_bytes": file_size,
            },
        )
        if r.status_code >= 400:
            raise RuntimeError(f"Failed to save clip: {r.text}")

        clean_kws = list({k.strip() for k in keywords if k.strip()})
        if clean_kws:
            kw_rows = [{"clip_id": clip_id, "user_id": uid, "keyword": k} for k in clean_kws]
            kr = self._http.post(f"{self.url}/rest/v1/clip_keywords", headers=self._base_headers(), json=kw_rows)
            if kr.status_code >= 400:
                raise RuntimeError(f"Failed to save keywords: {kr.text}")
        return clip_id

    def delete_clip(self, clip_id: str, storage_path: Optional[str], thumb_path: Optional[str]) -> None:
        r = self._http.delete(
            f"{self.url}/rest/v1/clips?id=eq.{clip_id}",
            headers=self._base_headers(),
        )
        r.raise_for_status()
        for path in [storage_path, thumb_path]:
            if path:
                try:
                    self._http.delete(
                        f"{self.url}/storage/v1/object/clip-media/{path}",
                        headers=self._base_headers(),
                    )
                except Exception:
                    pass

    def download_object_to_cache(self, storage_path: str) -> Path:
        ensure_dirs()
        safe_name = hashlib.sha256(storage_path.encode("utf-8")).hexdigest()[:16] + "_" + Path(storage_path).name
        local_path = CACHE_DIR / safe_name
        if local_path.exists() and local_path.stat().st_size > 0:
            return local_path
        r = self._http.get(
            f"{self.url}/storage/v1/object/authenticated/clip-media/{storage_path}",
            headers=self._base_headers(),
        )
        r.raise_for_status()
        local_path.write_bytes(r.content)
        return local_path

    def sync_clips_to_local(self) -> List[CachedClip]:
        r = self._http.get(
            f"{self.url}/rest/v1/clips?select=*,clip_keywords(keyword)&order=created_at.desc",
            headers=self._base_headers(),
        )
        r.raise_for_status()
        rows = r.json()
        result: List[CachedClip] = []
        for row in rows:
            local_media = None
            local_thumb = None
            if row.get("storage_path"):
                try:
                    local_media = str(self.download_object_to_cache(row["storage_path"]))
                except Exception:
                    pass
            if row.get("thumbnail_path"):
                try:
                    local_thumb = str(self.download_object_to_cache(row["thumbnail_path"]))
                except Exception:
                    pass
            kws = [k["keyword"] for k in (row.get("clip_keywords") or []) if k.get("keyword")]
            result.append(
                CachedClip(
                    id=row["id"],
                    title=row["title"],
                    media_type=row["media_type"],
                    storage_path=row.get("storage_path"),
                    thumbnail_path=row.get("thumbnail_path"),
                    text_content=row.get("text_content"),
                    mime_type=row.get("mime_type"),
                    duration_ms=row.get("duration_ms"),
                    has_audio=bool(row.get("has_audio")),
                    local_media_path=local_media,
                    local_thumb_path=local_thumb,
                    keywords=kws,
                )
            )
        return result
