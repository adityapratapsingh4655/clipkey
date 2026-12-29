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
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import coil.compose.rememberAsyncImagePainter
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
            MaterialTheme(
                colorScheme = darkColorScheme(
                    primary = Color(0xFF7C3AED),
                    secondary = Color(0xFFA78BFA),
                    background = Color(0xFF0B0D14),
                    surface = Color(0xFF161925),
                ),
            ) {
                Surface(modifier = Modifier.fillMaxSize(), color = Color(0xFF0B0D14)) {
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
            CircularProgressIndicator(color = Color(0xFF7C3AED))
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
        Text("ClipKey", style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold, color = Color(0xFFC4B5FD))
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
            modifier = Modifier.fillMaxWidth().height(50.dp),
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
    var statusText by remember { mutableStateOf("Syncing memes...") }
    var uploadMode by remember { mutableStateOf("video") } // video | image | text
    var titleInput by remember { mutableStateOf("") }
    var keywordsInput by remember { mutableStateOf("") }
    var textBodyInput by remember { mutableStateOf("") }
    var startSec by remember { mutableStateOf("0") }
    var endSec by remember { mutableStateOf("10") }
    var pickedUri by remember { mutableStateOf<Uri?>(null) }
    var testChatText by remember { mutableStateOf("") }

    val imm = ctx.getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager
    val isImeEnabled = imm.enabledInputMethodList.any { it.packageName == ctx.packageName }

    val mediaPicker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        pickedUri = uri
    }

    fun triggerSync() {
        scope.launch {
            statusText = "Syncing with cloud..."
            try {
                clips = api.syncClips(vault)
                statusText = "Synced ${clips.size} stored memes"
            } catch (e: Exception) {
                clips = vault.listAll()
                statusText = "Offline (${clips.size} cached): ${e.message}"
            }
        }
    }

    LaunchedEffect(Unit) { triggerSync() }

    LazyColumn(
        modifier = Modifier.fillMaxSize().padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("ClipKey Vault", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold, color = Color(0xFFC4B5FD))
                    Text("@$username • $statusText", color = Color(0xFF9CA3AF), style = MaterialTheme.typography.bodySmall)
                }
                TextButton(onClick = { triggerSync() }) { Text("↻ Sync") }
                TextButton(onClick = onSignedOut) { Text("Sign Out", color = Color(0xFFF87171)) }
            }
        }

        // Keyboard Setup Card
        item {
            Card(
                colors = CardDefaults.cardColors(containerColor = Color(0xFF161925)),
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(
                        if (isImeEnabled) "Keyboard Ready — Switch to ClipKey Meme Keyboard to type in WhatsApp/Instagram"
                        else "Step 1: Enable ClipKey Meme Keyboard in Android Settings",
                        color = if (isImeEnabled) Color(0xFF34D399) else Color(0xFFFBBF24),
                        fontWeight = FontWeight.SemiBold,
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = { ctx.startActivity(Intent(Settings.ACTION_INPUT_METHOD_SETTINGS)) }) {
                            Text("1. Enable")
                        }
                        OutlinedButton(onClick = { imm.showInputMethodPicker() }) {
                            Text("2. Switch Keyboard")
                        }
                    }
                    OutlinedTextField(
                        value = testChatText,
                        onValueChange = { testChatText = it },
                        label = { Text("Tap here to test ClipKey Keyboard...") },
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
        }

        // Add New Meme Card
        item {
            Card(
                colors = CardDefaults.cardColors(containerColor = Color(0xFF161925)),
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Add Meme", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, color = Color.White)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        FilterChip(selected = uploadMode == "video", onClick = { uploadMode = "video"; pickedUri = null }, label = { Text("Video <=10s") })
                        FilterChip(selected = uploadMode == "image", onClick = { uploadMode = "image"; pickedUri = null }, label = { Text("Image / GIF") })
                        FilterChip(selected = uploadMode == "text", onClick = { uploadMode = "text"; pickedUri = null }, label = { Text("Text") })
                    }

                    OutlinedTextField(value = titleInput, onValueChange = { titleInput = it }, label = { Text("Title") }, modifier = Modifier.fillMaxWidth())
                    OutlinedTextField(value = keywordsInput, onValueChange = { keywordsInput = it }, label = { Text("Trigger Keywords (comma-separated)") }, modifier = Modifier.fillMaxWidth())

                    if (uploadMode == "video") {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedTextField(value = startSec, onValueChange = { startSec = it }, label = { Text("Start (s)") }, modifier = Modifier.weight(1f))
                            OutlinedTextField(value = endSec, onValueChange = { endSec = it }, label = { Text("End (s, max +10s)") }, modifier = Modifier.weight(1f))
                        }
                    } else if (uploadMode == "text") {
                        OutlinedTextField(value = textBodyInput, onValueChange = { textBodyInput = it }, label = { Text("Meme Text / Copypasta") }, modifier = Modifier.fillMaxWidth())
                    }

                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        if (uploadMode != "text") {
                            OutlinedButton(onClick = {
                                mediaPicker.launch(if (uploadMode == "video") "video/*" else "image/*")
                            }) {
                                Text(if (pickedUri == null) "Pick ${uploadMode.uppercase()}" else "Selected ✓")
                            }
                        }
                        Button(
                            enabled = titleInput.isNotBlank() && keywordsInput.isNotBlank() && (uploadMode == "text" || pickedUri != null),
                            onClick = {
                                scope.launch {
                                    try {
                                        if (uploadMode == "video") {
                                            statusText = "Trimming video to <=10s with audio..."
                                            val sMs = ((startSec.toDoubleOrNull() ?: 0.0) * 1000).toLong()
                                            val eMs = ((endSec.toDoubleOrNull() ?: 10.0) * 1000).toLong()
                                            val (cs, ce) = VideoTrimmerHelper.clampWindow(sMs, eMs)
                                            val outFile = File(ctx.cacheDir, "trimmed_${System.currentTimeMillis()}.mp4")
                                            VideoTrimmerHelper.trimToMax10Seconds(ctx, pickedUri!!, cs, ce, outFile)
                                            api.uploadClip(titleInput.trim(), "video", keywordsInput.split(","), outFile, "video/mp4", (ce - cs).toInt(), true)
                                        } else if (uploadMode == "image") {
                                            statusText = "Uploading image..."
                                            val mime = ctx.contentResolver.getType(pickedUri!!) ?: "image/jpeg"
                                            val ext = if (mime.contains("gif")) "gif" else if (mime.contains("png")) "png" else "jpg"
                                            val tmp = File(ctx.cacheDir, "img_${System.currentTimeMillis()}.$ext")
                                            ctx.contentResolver.openInputStream(pickedUri!!)?.use { inp -> tmp.outputStream().use { out -> inp.copyTo(out) } }
                                            api.uploadClip(titleInput.trim(), if (ext == "gif") "gif" else "image", keywordsInput.split(","), tmp, mime, null, false)
                                        } else {
                                            statusText = "Saving text meme..."
                                            api.uploadClip(titleInput.trim(), "text", keywordsInput.split(","), null, "text/plain", null, false, textBodyInput.trim())
                                        }
                                        pickedUri = null
                                        titleInput = ""
                                        keywordsInput = ""
                                        textBodyInput = ""
                                        triggerSync()
                                    } catch (e: Exception) {
                                        statusText = "Upload error: ${e.message}"
                                    }
                                }
                            },
                        ) { Text("Save Meme") }
                    }
                }
            }
        }

        item {
            Text("Stored Memes (${clips.size})", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, color = Color.White)
        }

        items(clips, key = { it.id }) { c ->
            Card(
                colors = CardDefaults.cardColors(containerColor = Color(0xFF161925)),
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(
                    modifier = Modifier.padding(12.dp).fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    val imgPath = c.localThumbPath ?: if (c.mediaType in listOf("image", "gif")) c.localMediaPath else null
                    if (imgPath != null && File(imgPath).exists()) {
                        Image(
                            painter = rememberAsyncImagePainter(File(imgPath)),
                            contentDescription = c.title,
                            contentScale = ContentScale.Crop,
                            modifier = Modifier.size(64.dp).clip(RoundedCornerShape(10.dp)),
                        )
                    } else {
                        Box(
                            modifier = Modifier.size(64.dp).clip(RoundedCornerShape(10.dp)).background(Color(0xFF0B0D14)),
                            contentAlignment = Alignment.Center,
                        ) {
                            Text(c.mediaType.uppercase(), color = Color(0xFFA78BFA), style = MaterialTheme.typography.labelSmall)
                        }
                    }

                    Column(modifier = Modifier.weight(1f)) {
                        Text(c.title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, color = Color.White)
                        val dur = if (c.durationMs != null) " • ${String.format("%.1f", c.durationMs / 1000.0)}s${if (c.hasAudio) " 🔊" else ""}" else ""
                        Text("${c.mediaType.uppercase()}$dur", color = Color(0xFFA78BFA), style = MaterialTheme.typography.labelSmall)
                        Text("Keywords: ${c.keywords.joinToString(", ")}", color = Color(0xFF9CA3AF), style = MaterialTheme.typography.bodySmall)
                    }

                    TextButton(onClick = {
                        scope.launch {
                            try {
                                api.deleteClip(c.id)
                                triggerSync()
                            } catch (e: Exception) {
                                statusText = "Delete failed: ${e.message}"
                            }
                        }
                    }) {
                        Text("Delete", color = Color(0xFFF87171))
                    }
                }
            }
        }
    }
}
