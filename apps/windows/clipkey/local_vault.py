import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from clipkey.config import DB_PATH, ensure_dirs


@dataclass
class CachedClip:
    id: str
    title: str
    media_type: str
    storage_path: Optional[str]
    thumbnail_path: Optional[str]
    text_content: Optional[str]
    mime_type: Optional[str]
    duration_ms: Optional[int]
    has_audio: bool
    local_media_path: Optional[str]
    local_thumb_path: Optional[str]
    keywords: List[str]


class LocalVault:
    def __init__(self, db_path: Path = DB_PATH) -> None:
        ensure_dirs()
        self.db_path = db_path
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS clips (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    media_type TEXT NOT NULL,
                    storage_path TEXT,
                    thumbnail_path TEXT,
                    text_content TEXT,
                    mime_type TEXT,
                    duration_ms INTEGER,
                    has_audio INTEGER NOT NULL DEFAULT 0,
                    local_media_path TEXT,
                    local_thumb_path TEXT
                );
                CREATE TABLE IF NOT EXISTS clip_keywords (
                    clip_id TEXT NOT NULL,
                    keyword TEXT NOT NULL,
                    keyword_norm TEXT NOT NULL,
                    PRIMARY KEY (clip_id, keyword_norm),
                    FOREIGN KEY (clip_id) REFERENCES clips(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_kw_norm ON clip_keywords (keyword_norm);
                """
            )

    def replace_all(self, clips: List[CachedClip]) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM clip_keywords")
            conn.execute("DELETE FROM clips")
            for c in clips:
                conn.execute(
                    """
                    INSERT INTO clips (
                        id, title, media_type, storage_path, thumbnail_path,
                        text_content, mime_type, duration_ms, has_audio,
                        local_media_path, local_thumb_path
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        c.id,
                        c.title,
                        c.media_type,
                        c.storage_path,
                        c.thumbnail_path,
                        c.text_content,
                        c.mime_type,
                        c.duration_ms,
                        1 if c.has_audio else 0,
                        c.local_media_path,
                        c.local_thumb_path,
                    ),
                )
                for kw in c.keywords:
                    norm = kw.strip().lower()
                    if norm:
                        conn.execute(
                            "INSERT OR IGNORE INTO clip_keywords (clip_id, keyword, keyword_norm) VALUES (?, ?, ?)",
                            (c.id, kw.strip(), norm),
                        )

    def search_keyword(self, query: str, limit: int = 5, exact_first: bool = True) -> List[CachedClip]:
        q = query.strip().lower()
        if not q:
            return []
        with self._connect() as conn:
            if exact_first:
                rows = conn.execute(
                    """
                    SELECT DISTINCT c.*, CASE
                        WHEN k.keyword_norm = ? THEN 0
                        WHEN k.keyword_norm LIKE ? THEN 1
                        ELSE 2
                    END AS rank_order
                    FROM clips c
                    LEFT JOIN clip_keywords k ON k.clip_id = c.id
                    WHERE k.keyword_norm = ? OR k.keyword_norm LIKE ? OR lower(c.title) LIKE ?
                    ORDER BY rank_order ASC, c.title ASC
                    LIMIT ?
                    """,
                    (q, f"{q}%", q, f"{q}%", f"%{q}%", limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT DISTINCT c.*
                    FROM clips c
                    JOIN clip_keywords k ON k.clip_id = c.id
                    WHERE k.keyword_norm LIKE ?
                    ORDER BY c.title ASC
                    LIMIT ?
                    """,
                    (f"{q}%", limit),
                ).fetchall()

            results: List[CachedClip] = []
            for r in rows:
                kw_rows = conn.execute(
                    "SELECT keyword FROM clip_keywords WHERE clip_id = ?",
                    (r["id"],),
                ).fetchall()
                results.append(
                    CachedClip(
                        id=r["id"],
                        title=r["title"],
                        media_type=r["media_type"],
                        storage_path=r["storage_path"],
                        thumbnail_path=r["thumbnail_path"],
                        text_content=r["text_content"],
                        mime_type=r["mime_type"],
                        duration_ms=r["duration_ms"],
                        has_audio=bool(r["has_audio"]),
                        local_media_path=r["local_media_path"],
                        local_thumb_path=r["local_thumb_path"],
                        keywords=[kr["keyword"] for kr in kw_rows],
                    )
                )
            return results

    def list_all(self) -> List[CachedClip]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM clips ORDER BY title ASC").fetchall()
            results: List[CachedClip] = []
            for r in rows:
                kw_rows = conn.execute(
                    "SELECT keyword FROM clip_keywords WHERE clip_id = ?",
                    (r["id"],),
                ).fetchall()
                results.append(
                    CachedClip(
                        id=r["id"],
                        title=r["title"],
                        media_type=r["media_type"],
                        storage_path=r["storage_path"],
                        thumbnail_path=r["thumbnail_path"],
                        text_content=r["text_content"],
                        mime_type=r["mime_type"],
                        duration_ms=r["duration_ms"],
                        has_audio=bool(r["has_audio"]),
                        local_media_path=r["local_media_path"],
                        local_thumb_path=r["local_thumb_path"],
                        keywords=[kr["keyword"] for kr in kw_rows],
                    )
                )
            return results

    def clear(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM clip_keywords")
            conn.execute("DELETE FROM clips")
