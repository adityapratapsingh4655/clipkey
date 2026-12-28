package com.clipkey.app

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import android.view.inputmethod.InputMethodManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.clipkey.app.data.*
import com.clipkey.app.media.VideoTrimmerHelper
import kotlinx.coroutines.launch
import java.io.File

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val authStore = AuthStore(this)
        val vault = LocalVaultStore(this)
        val api = SupabaseApi()

        setContent {
            MaterialTheme(colorScheme = darkColorScheme(primary = Color(0xFF7C3AED), background = Color(0xFF0F1117))) {
                Surface(modifier = Modifier.fillMaxSize(), color = Color(0xFF0F1117)) {
                    ClipKeyRoot(authStore = authStore, vault = vault, api = api)
                }
            }
        }
    }
}

@Composable
fun ClipKeyRoot(authStore: AuthStore, vault: LocalVaultStore, api: SupabaseApi) {
    val scope = rememberCoroutineScope()
    var session by remember { mutableStateOf<StoredSession?>(null) }
    var checkingSaved by remember { mutableStateOf(true) }

    LaunchedEffect(Unit) {
        val saved = authStore.loadSession()
        if (saved != null && saved.rememberMe) {
            try {
                val refreshed = api.refreshSession(saved)
                authStore.saveSession(refreshed)
                session = refreshed
            } catch (_: Exception) {
                authStore.clear()
            }
        }
        checkingSaved = false
    }

    if (checkingSaved) {
        Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
            CircularProgressIndicator()
        }
        return
    }

    if (session == null) {
        AuthScreen(
            api = api,
            onAuthenticated = { newSess ->
                authStore.saveSession(newSess)
                session = newSess
            },
        )
    } else {
        VaultScreen(
            api = api,
            vault = vault,
            username = session!!.username,
            onSignedOut = {
                scope.launch {
                    api.signOutGlobal()
                    authStore.clear()
                    session = null
                }
            },
        )
    }
}

@Composable
fun AuthScreen(api: SupabaseApi, onAuthenticated: (StoredSession) -> Unit) {
    val scope = rememberCoroutineScope()
    var isSignup by remember { mutableStateOf(false) }
    var username by remember { mutableStateOf("") }
    var email by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var rememberMe by remember { mutableStateOf(true) }
    var errorMsg by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(false) }

    Column(
        modifier = Modifier.fillMaxSize().padding(24.dp),
        verticalArrangement = Arrangement.Center,
    ) {
        Text("ClipKey", style = MaterialTheme.typography.headlineLarge, color = Color(0xFFC4B5FD))
        Text("10s Meme & Video Keyboard", color = Color(0xFF9CA3AF))
        Spacer(Modifier.height(20.dp))

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(selected = !isSignup, onClick = { isSignup = false; errorMsg = null }, label = { Text("Log In") })
            FilterChip(selected = isSignup, onClick = { isSignup = true; errorMsg = null }, label = { Text("Create Account") })
        }
        Spacer(Modifier.height(12.dp))

        OutlinedTextField(
            value = username,
            onValueChange = { username = it },
            label = { Text(if (isSignup) "Create Username" else "Username or Email") },
            modifier = Modifier.fillMaxWidth(),
        )
        if (isSignup) {
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(
                value = email,
                onValueChange = { email = it },
                label = { Text("Recovery Email (Optional)") },
                modifier = Modifier.fillMaxWidth(),
            )
        }
        Spacer(Modifier.height(8.dp))
        OutlinedTextField(
            value = password,
            onValueChange = { password = it },
            label = { Text("Password") },
            visualTransformation = PasswordVisualTransformation(),
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(Modifier.height(8.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Checkbox(checked = rememberMe, onCheckedChange = { rememberMe = it })
            Text("Remember me (stay signed in)", color = Color.White)
        }

        errorMsg?.let {
            Text(it, color = Color(0xFFF87171), modifier = Modifier.padding(vertical = 6.dp))
        }

        Spacer(Modifier.height(12.dp))
        Button(
            enabled = !loading,
            modifier = Modifier.fillMaxWidth(),
            onClick = {
                loading = true
                errorMsg = null
                scope.launch {
                    try {
                        val s = if (isSignup) {
                            api.signup(username, password, email, rememberMe)
                        } else {
                            api.login(username, password, rememberMe)
                        }
                        onAuthenticated(s)
                    } catch (e: Exception) {
                        errorMsg = e.message
                    } finally {
                        loading = false
                    }
                }
            },
        ) {
            Text(if (loading) "Please wait..." else if (isSignup) "Create Account" else "Sign In")
        }
    }
}

@Composable
fun VaultScreen(api: SupabaseApi, vault: LocalVaultStore, username: String, onSignedOut: () -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var clips by remember { mutableStateOf(vault.listAll()) }
    var statusText by remember { mutableStateOf("Signed in as @$username") }
    var titleInput by remember { mutableStateOf("") }
    var keywordsInput by remember { mutableStateOf("") }
    var startSec by remember { mutableStateOf("0") }
    var endSec by remember { mutableStateOf("10") }
    var pickedVideoUri by remember { mutableStateOf<Uri?>(null) }

    val videoPicker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        pickedVideoUri = uri
    }

    LaunchedEffect(Unit) {
        try {
            clips = api.syncClips(vault)
            statusText = "Synced ${clips.size} clips"
        } catch (e: Exception) {
            statusText = "Offline cache (${clips.size} clips)"
        }
    }

    Column(modifier = Modifier.fillMaxSize().padding(16.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
            Text("ClipKey (@$username)", style = MaterialTheme.typography.titleLarge, modifier = Modifier.weight(1f))
            TextButton(onClick = onSignedOut) { Text("Sign Out") }
        }
        Text(statusText, color = Color(0xFF9CA3AF))
        Spacer(Modifier.height(10.dp))

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = {
                ctx.startActivity(Intent(Settings.ACTION_INPUT_METHOD_SETTINGS))
            }) { Text("1. Enable Keyboard") }
            OutlinedButton(onClick = {
                val imm = ctx.getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager
                imm.showInputMethodPicker()
            }) { Text("2. Switch Keyboard") }
        }

        Spacer(Modifier.height(12.dp))
        OutlinedTextField(value = titleInput, onValueChange = { titleInput = it }, label = { Text("Clip Title") }, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(value = keywordsInput, onValueChange = { keywordsInput = it }, label = { Text("Keywords (comma-separated)") }, modifier = Modifier.fillMaxWidth())
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 6.dp)) {
            OutlinedTextField(value = startSec, onValueChange = { startSec = it }, label = { Text("Start (s)") }, modifier = Modifier.weight(1f))
            OutlinedTextField(value = endSec, onValueChange = { endSec = it }, label = { Text("End (s, max +10s)") }, modifier = Modifier.weight(1f))
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 8.dp)) {
            OutlinedButton(onClick = { videoPicker.launch("video/*") }) {
                Text(if (pickedVideoUri == null) "Pick Video" else "Video Selected")
            }
            Button(
                enabled = pickedVideoUri != null && titleInput.isNotBlank() && keywordsInput.isNotBlank(),
                onClick = {
                    val uri = pickedVideoUri ?: return@Button
                    scope.launch {
                        try {
                            statusText = "Trimming to <=10s with audio..."
                            val sMs = ((startSec.toDoubleOrNull() ?: 0.0) * 1000).toLong()
                            val eMs = ((endSec.toDoubleOrNull() ?: 10.0) * 1000).toLong()
                            val (cs, ce) = VideoTrimmerHelper.clampWindow(sMs, eMs)
                            val outFile = File(ctx.cacheDir, "trimmed_${System.currentTimeMillis()}.mp4")
                            VideoTrimmerHelper.trimToMax10Seconds(ctx, uri, cs, ce, outFile)
                            api.uploadClip(
                                title = titleInput.trim(),
                                mediaType = "video",
                                keywords = keywordsInput.split(","),
                                mediaFile = outFile,
                                mimeType = "video/mp4",
                                durationMs = (ce - cs).toInt(),
                                hasAudio = true,
                            )
                            clips = api.syncClips(vault)
                            pickedVideoUri = null
                            titleInput = ""
                            keywordsInput = ""
                            statusText = "Uploaded & synced (${clips.size} clips)"
                        } catch (e: Exception) {
                            statusText = "Error: ${e.message}"
                        }
                    }
                },
            ) { Text("Trim & Upload") }
        }

        Spacer(Modifier.height(12.dp))
        LazyColumn(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            items(clips) { c ->
                Card(modifier = Modifier.fillMaxWidth()) {
                    Column(modifier = Modifier.padding(12.dp)) {
                        Text("${c.title} [${c.mediaType.uppercase()}]", style = MaterialTheme.typography.titleMedium)
                        Text("Keywords: ${c.keywords.joinToString(", ")}", color = Color(0xFFA78BFA))
                    }
                }
            }
        }
    }
}
