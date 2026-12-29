package com.clipkey.app.data

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import java.io.File

data class LocalClip(
    val id: String,
    val title: String,
    val mediaType: String,
    val storagePath: String?,
    val thumbnailPath: String?,
    val textContent: String?,
    val mimeType: String?,
    val durationMs: Int?,
    val hasAudio: Boolean,
    val localMediaPath: String?,
    val localThumbPath: String?,
    val keywords: List<String>,
)

class LocalVaultStore(private val context: Context) :
    SQLiteOpenHelper(context, "clipkey_vault.db", null, 1) {

    val cacheDir: File by lazy {
        File(context.filesDir, "clipkey_cache").apply { mkdirs() }
    }

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE clips (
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
            )
            """.trimIndent(),
        )
        db.execSQL(
            """
            CREATE TABLE clip_keywords (
                clip_id TEXT NOT NULL,
                keyword TEXT NOT NULL,
                keyword_norm TEXT NOT NULL,
                PRIMARY KEY (clip_id, keyword_norm)
            )
            """.trimIndent(),
        )
        db.execSQL("CREATE INDEX idx_android_kw ON clip_keywords (keyword_norm)")
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        db.execSQL("DROP TABLE IF EXISTS clip_keywords")
        db.execSQL("DROP TABLE IF EXISTS clips")
        onCreate(db)
    }

    fun replaceAll(clips: List<LocalClip>) {
        val db = writableDatabase
        db.beginTransaction()
        try {
            db.delete("clip_keywords", null, null)
            db.delete("clips", null, null)
            for (c in clips) {
                val cv = ContentValues().apply {
                    put("id", c.id)
                    put("title", c.title)
                    put("media_type", c.mediaType)
                    put("storage_path", c.storagePath)
                    put("thumbnail_path", c.thumbnailPath)
                    put("text_content", c.textContent)
                    put("mime_type", c.mimeType)
                    if (c.durationMs != null) put("duration_ms", c.durationMs) else putNull("duration_ms")
                    put("has_audio", if (c.hasAudio) 1 else 0)
                    put("local_media_path", c.localMediaPath)
                    put("local_thumb_path", c.localThumbPath)
                }
                db.insert("clips", null, cv)
                for (kw in c.keywords) {
                    val norm = kw.trim().lowercase()
                    if (norm.isNotEmpty()) {
                        val kcv = ContentValues().apply {
                            put("clip_id", c.id)
                            put("keyword", kw.trim())
                            put("keyword_norm", norm)
                        }
                        db.insertWithOnConflict("clip_keywords", null, kcv, SQLiteDatabase.CONFLICT_IGNORE)
                    }
                }
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    fun searchByKeyword(query: String, limit: Int = 8): List<LocalClip> {
        val q = query.trim().lowercase()
        if (q.isEmpty()) return emptyList()
        val db = readableDatabase
        val results = mutableListOf<LocalClip>()
        val sql = """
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
        """.trimIndent()
        db.rawQuery(sql, arrayOf(q, "$q%", q, "$q%", "%$q%", limit.toString())).use { cur ->
            while (cur.moveToNext()) {
                val id = cur.getString(cur.getColumnIndexOrThrow("id"))
                results.add(
                    LocalClip(
                        id = id,
                        title = cur.getString(cur.getColumnIndexOrThrow("title")),
                        mediaType = cur.getString(cur.getColumnIndexOrThrow("media_type")),
                        storagePath = cur.getString(cur.getColumnIndexOrThrow("storage_path")),
                        thumbnailPath = cur.getString(cur.getColumnIndexOrThrow("thumbnail_path")),
                        textContent = cur.getString(cur.getColumnIndexOrThrow("text_content")),
                        mimeType = cur.getString(cur.getColumnIndexOrThrow("mime_type")),
                        durationMs = if (cur.isNull(cur.getColumnIndexOrThrow("duration_ms"))) null else cur.getInt(cur.getColumnIndexOrThrow("duration_ms")),
                        hasAudio = cur.getInt(cur.getColumnIndexOrThrow("has_audio")) == 1,
                        localMediaPath = cur.getString(cur.getColumnIndexOrThrow("local_media_path")),
                        localThumbPath = cur.getString(cur.getColumnIndexOrThrow("local_thumb_path")),
                        keywords = getKeywordsForClip(db, id),
                    ),
                )
            }
        }
        return results
    }

    fun listAll(): List<LocalClip> {
        val db = readableDatabase
        val results = mutableListOf<LocalClip>()
        db.rawQuery("SELECT * FROM clips ORDER BY title ASC", null).use { cur ->
            while (cur.moveToNext()) {
                val id = cur.getString(cur.getColumnIndexOrThrow("id"))
                results.add(
                    LocalClip(
                        id = id,
                        title = cur.getString(cur.getColumnIndexOrThrow("title")),
                        mediaType = cur.getString(cur.getColumnIndexOrThrow("media_type")),
                        storagePath = cur.getString(cur.getColumnIndexOrThrow("storage_path")),
                        thumbnailPath = cur.getString(cur.getColumnIndexOrThrow("thumbnail_path")),
                        textContent = cur.getString(cur.getColumnIndexOrThrow("text_content")),
                        mimeType = cur.getString(cur.getColumnIndexOrThrow("mime_type")),
                        durationMs = if (cur.isNull(cur.getColumnIndexOrThrow("duration_ms"))) null else cur.getInt(cur.getColumnIndexOrThrow("duration_ms")),
                        hasAudio = cur.getInt(cur.getColumnIndexOrThrow("has_audio")) == 1,
                        localMediaPath = cur.getString(cur.getColumnIndexOrThrow("local_media_path")),
                        localThumbPath = cur.getString(cur.getColumnIndexOrThrow("local_thumb_path")),
                        keywords = getKeywordsForClip(db, id),
                    ),
                )
            }
        }
        return results
    }

    private fun getKeywordsForClip(db: SQLiteDatabase, clipId: String): List<String> {
        val kws = mutableListOf<String>()
        db.rawQuery("SELECT keyword FROM clip_keywords WHERE clip_id = ?", arrayOf(clipId)).use { kc ->
            while (kc.moveToNext()) {
                kws.add(kc.getString(0))
            }
        }
        return kws
    }
}
