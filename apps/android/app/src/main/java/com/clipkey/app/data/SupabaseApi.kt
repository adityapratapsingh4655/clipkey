package com.clipkey.app.data

import com.clipkey.app.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.UUID
import java.util.concurrent.TimeUnit

class ApiException(message: String) : Exception(message)

class SupabaseApi {
    private val baseUrl = BuildConfig.SUPABASE_URL.trimEnd('/')
    private val apiKey = BuildConfig.SUPABASE_KEY
    private val jsonType = "application/json; charset=utf-8".toMediaType()

    private val client = OkHttpClient.Builder()
        .connectTimeout(25, TimeUnit.SECONDS)
        .readTimeout(45, TimeUnit.SECONDS)
        .build()

    var session: StoredSession? = null

    suspend fun login(identifier: String, password: String, rememberMe: Boolean): StoredSession =
        withContext(Dispatchers.IO) {
            val body = JSONObject()
                .put("identifier", identifier.trim())
                .put("password", password)
                .toString()
                .toRequestBody(jsonType)
            val req = Request.Builder()
                .url("$baseUrl/functions/v1/auth-login")
                .addHeader("apikey", apiKey)
                .addHeader("Authorization", "Bearer $apiKey")
                .post(body)
                .build()
            client.newCall(req).execute().use { resp ->
                val obj = JSONObject(resp.body?.string() ?: "{}")
                if (!resp.isSuccessful || !obj.has("session")) {
                    throw ApiException(obj.optString("error", "Invalid username or password."))
                }
                val s = obj.getJSONObject("session")
                val u = obj.getJSONObject("user")
                val sess = StoredSession(
                    accessToken = s.getString("access_token"),
                    refreshToken = s.getString("refresh_token"),
                    userId = u.getString("id"),
                    username = obj.optString("username", identifier.trim()),
                    rememberMe = rememberMe,
                )
                session = sess
                sess
            }
        }

    suspend fun signup(username: String, password: String, email: String, rememberMe: Boolean): StoredSession =
        withContext(Dispatchers.IO) {
            val body = JSONObject()
                .put("username", username.trim())
                .put("password", password)
                .put("email", email.trim())
                .toString()
                .toRequestBody(jsonType)
            val req = Request.Builder()
                .url("$baseUrl/functions/v1/auth-signup")
                .addHeader("apikey", apiKey)
                .addHeader("Authorization", "Bearer $apiKey")
                .post(body)
                .build()
            client.newCall(req).execute().use { resp ->
                val obj = JSONObject(resp.body?.string() ?: "{}")
                if (!resp.isSuccessful || !obj.has("session")) {
                    throw ApiException(obj.optString("error", "Sign up failed."))
                }
                val s = obj.getJSONObject("session")
                val u = obj.getJSONObject("user")
                val sess = StoredSession(
                    accessToken = s.getString("access_token"),
                    refreshToken = s.getString("refresh_token"),
                    userId = u.getString("id"),
                    username = obj.optString("username", username.trim()),
                    rememberMe = rememberMe,
                )
                session = sess
                sess
            }
        }

    suspend fun refreshSession(stored: StoredSession): StoredSession =
        withContext(Dispatchers.IO) {
            val body = JSONObject().put("refresh_token", stored.refreshToken).toString().toRequestBody(jsonType)
            val req = Request.Builder()
                .url("$baseUrl/auth/v1/token?grant_type=refresh_token")
                .addHeader("apikey", apiKey)
                .post(body)
                .build()
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) throw ApiException("Session expired")
                val obj = JSONObject(resp.body?.string() ?: "{}")
                val u = obj.getJSONObject("user")
                val refreshed = StoredSession(
                    accessToken = obj.getString("access_token"),
                    refreshToken = obj.getString("refresh_token"),
                    userId = u.getString("id"),
                    username = stored.username,
                    rememberMe = stored.rememberMe,
                )
                session = refreshed
                refreshed
            }
        }

    suspend fun syncClips(vault: LocalVaultStore): List<LocalClip> = withContext(Dispatchers.IO) {
        val active = session ?: throw ApiException("Not signed in")
        val req = Request.Builder()
            .url("$baseUrl/rest/v1/clips?select=*,clip_keywords(keyword)&order=created_at.desc")
            .addHeader("apikey", apiKey)
            .addHeader("Authorization", "Bearer ${active.accessToken}")
            .get()
            .build()
        client.newCall(req).execute().use { resp ->
            if (!resp.isSuccessful) throw ApiException("Sync failed (${resp.code})")
            val arr = JSONArray(resp.body?.string() ?: "[]")
            val list = mutableListOf<LocalClip>()
            for (i in 0 until arr.length()) {
                val item = arr.getJSONObject(i)
                val storagePath = item.optString("storage_path", "").ifEmpty { null }
                val thumbPath = item.optString("thumbnail_path", "").ifEmpty { null }
                val localMedia = storagePath?.let { downloadToCache(active.accessToken, it, vault.cacheDir) }
                val localThumb = thumbPath?.let { downloadToCache(active.accessToken, it, vault.cacheDir) }
                val kwArr = item.optJSONArray("clip_keywords") ?: JSONArray()
                val kws = (0 until kwArr.length()).mapNotNull { idx ->
                    kwArr.getJSONObject(idx).optString("keyword", "").ifEmpty { null }
                }
                list.add(
                    LocalClip(
                        id = item.getString("id"),
                        title = item.getString("title"),
                        mediaType = item.getString("media_type"),
                        storagePath = storagePath,
                        thumbnailPath = thumbPath,
                        textContent = item.optString("text_content", "").ifEmpty { null },
                        mimeType = item.optString("mime_type", "").ifEmpty { null },
                        durationMs = if (item.isNull("duration_ms")) null else item.getInt("duration_ms"),
                        hasAudio = item.optBoolean("has_audio", false),
                        localMediaPath = localMedia,
                        localThumbPath = localThumb,
                        keywords = kws,
                    ),
                )
            }
            vault.replaceAll(list)
            list
        }
    }

    private fun downloadToCache(accessToken: String, storagePath: String, cacheDir: File): String? {
        val safeName = storagePath.replace("/", "_")
        val dest = File(cacheDir, safeName)
        if (dest.exists() && dest.length() > 0) return dest.absolutePath
        val req = Request.Builder()
            .url("$baseUrl/storage/v1/object/authenticated/clip-media/$storagePath")
            .addHeader("apikey", apiKey)
            .addHeader("Authorization", "Bearer $accessToken")
            .get()
            .build()
        return try {
            client.newCall(req).execute().use { resp ->
                if (!resp.isSuccessful) return null
                resp.body?.byteStream()?.use { input ->
                    dest.outputStream().use { out -> input.copyTo(out) }
                }
                dest.absolutePath
            }
        } catch (_: Exception) {
            null
        }
    }

    suspend fun uploadClip(
        title: String,
        mediaType: String,
        keywords: List<String>,
        mediaFile: File?,
        mimeType: String?,
        durationMs: Int?,
        hasAudio: Boolean,
        textContent: String? = null,
    ) = withContext(Dispatchers.IO) {
        val active = session ?: throw ApiException("Not signed in")
        val clipId = UUID.randomUUID().toString()
        var storagePath: String? = null
        var sizeBytes: Long? = null

        if (mediaFile != null && mediaFile.exists()) {
            val ext = mediaFile.extension.ifEmpty { "mp4" }
            storagePath = "${active.userId}/$clipId.$ext"
            val mType = (mimeType ?: "application/octet-stream").toMediaType()
            val uploadReq = Request.Builder()
                .url("$baseUrl/storage/v1/object/clip-media/$storagePath")
                .addHeader("apikey", apiKey)
                .addHeader("Authorization", "Bearer ${active.accessToken}")
                .addHeader("x-upsert", "true")
                .post(mediaFile.asRequestBody(mType))
                .build()
            client.newCall(uploadReq).execute().use { resp ->
                if (!resp.isSuccessful) throw ApiException("Upload failed (${resp.code})")
            }
            sizeBytes = mediaFile.length()
        }

        val clipJson = JSONObject()
            .put("id", clipId)
            .put("user_id", active.userId)
            .put("title", title)
            .put("media_type", mediaType)
            .put("storage_path", storagePath)
            .put("text_content", textContent)
            .put("mime_type", mimeType)
            .put("duration_ms", durationMs)
            .put("has_audio", hasAudio)
            .put("source_platform", if (mediaType == "text") "text" else "upload")
            .put("file_size_bytes", sizeBytes)

        val clipReq = Request.Builder()
            .url("$baseUrl/rest/v1/clips")
            .addHeader("apikey", apiKey)
            .addHeader("Authorization", "Bearer ${active.accessToken}")
            .post(clipJson.toString().toRequestBody(jsonType))
            .build()
        client.newCall(clipReq).execute().use { resp ->
            if (!resp.isSuccessful) throw ApiException("Save clip failed (${resp.code})")
        }

        val kwArr = JSONArray()
        keywords.map { it.trim() }.filter { it.isNotEmpty() }.distinct().forEach { kw ->
            kwArr.put(
                JSONObject()
                    .put("clip_id", clipId)
                    .put("user_id", active.userId)
                    .put("keyword", kw),
            )
        }
        if (kwArr.length() > 0) {
            val kwReq = Request.Builder()
                .url("$baseUrl/rest/v1/clip_keywords")
                .addHeader("apikey", apiKey)
                .addHeader("Authorization", "Bearer ${active.accessToken}")
                .post(kwArr.toString().toRequestBody(jsonType))
                .build()
            client.newCall(kwReq).execute().use { resp ->
                if (!resp.isSuccessful) throw ApiException("Save keywords failed")
            }
        }
    }

    suspend fun deleteClip(clipId: String) = withContext(Dispatchers.IO) {
        val active = session ?: throw ApiException("Not signed in")
        val req = Request.Builder()
            .url("$baseUrl/rest/v1/clips?id=eq.$clipId")
            .addHeader("apikey", apiKey)
            .addHeader("Authorization", "Bearer ${active.accessToken}")
            .delete()
            .build()
        client.newCall(req).execute().use { resp ->
            if (!resp.isSuccessful) throw ApiException("Delete failed (${resp.code})")
        }
    }

    suspend fun signOutGlobal() = withContext(Dispatchers.IO) {
        val active = session ?: return@withContext
        val req = Request.Builder()
            .url("$baseUrl/auth/v1/logout?scope=global")
            .addHeader("apikey", apiKey)
            .addHeader("Authorization", "Bearer ${active.accessToken}")
            .post("{}".toRequestBody(jsonType))
            .build()
        try {
            client.newCall(req).execute().close()
        } catch (_: Exception) {
        }
        session = null
    }
}
