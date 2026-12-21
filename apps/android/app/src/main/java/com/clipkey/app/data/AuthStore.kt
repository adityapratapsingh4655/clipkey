package com.clipkey.app.data

import android.content.Context
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey

data class StoredSession(
    val accessToken: String,
    val refreshToken: String,
    val userId: String,
    val username: String,
    val rememberMe: Boolean = true,
)

class AuthStore(context: Context) {
    private val masterKey = MasterKey.Builder(context)
        .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
        .build()

    private val prefs = EncryptedSharedPreferences.create(
        context,
        "clipkey_secure_auth",
        masterKey,
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
    )

    fun saveSession(session: StoredSession) {
        if (!session.rememberMe) {
            clear()
            return
        }
        prefs.edit()
            .putString("access_token", session.accessToken)
            .putString("refresh_token", session.refreshToken)
            .putString("user_id", session.userId)
            .putString("username", session.username)
            .putBoolean("remember_me", true)
            .apply()
    }

    fun loadSession(): StoredSession? {
        val refresh = prefs.getString("refresh_token", null) ?: return null
        val access = prefs.getString("access_token", null) ?: return null
        val uid = prefs.getString("user_id", null) ?: return null
        val username = prefs.getString("username", null) ?: return null
        val remember = prefs.getBoolean("remember_me", true)
        return StoredSession(access, refresh, uid, username, remember)
    }

    fun clear() {
        prefs.edit().clear().apply()
    }
}
