package com.clipkey.app.ime

import android.content.Context
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.inputmethodservice.InputMethodService
import android.media.ThumbnailUtils
import android.os.Build
import android.provider.MediaStore
import android.util.Size
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.Button
import android.widget.HorizontalScrollView
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import com.clipkey.app.data.AuthStore
import com.clipkey.app.data.LocalClip
import com.clipkey.app.data.LocalVaultStore
import com.clipkey.app.data.SupabaseApi
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import java.io.File

class ClipKeyImeService : InputMethodService() {

    private lateinit var vault: LocalVaultStore
    private lateinit var authStore: AuthStore
    private val api = SupabaseApi()
    private val serviceScope = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    private lateinit var suggestionRow: LinearLayout
    private lateinit var keysContainer: LinearLayout
    private var isCaps = false
    private var isSymbols = false
    private var lastSyncMs = 0L

    private val alphaRows = listOf(
        listOf("q", "w", "e", "r", "t", "y", "u", "i", "o", "p"),
        listOf("a", "s", "d", "f", "g", "h", "j", "k", "l"),
        listOf("CAPS", "z", "x", "c", "v", "b", "n", "m", "DEL"),
        listOf("SYM", "GLOBE", ",", "SPACE", ".", "ENTER"),
    )

    private val symbolRows = listOf(
        listOf("1", "2", "3", "4", "5", "6", "7", "8", "9", "0"),
        listOf("@", "#", "$", "_", "&", "-", "+", "(", ")"),
        listOf("!", "\"", "'", ":", ";", "/", "?", "*", "DEL"),
        listOf("ABC", "GLOBE", ",", "SPACE", ".", "ENTER"),
    )

    override fun onCreate() {
        super.onCreate()
        vault = LocalVaultStore(this)
        authStore = AuthStore(this)
    }

    override fun onDestroy() {
        serviceScope.cancel()
        super.onDestroy()
    }

    override fun onStartInputView(info: EditorInfo?, restarting: Boolean) {
        super.onStartInputView(info, restarting)
        syncIfNeeded()
        refreshSuggestions()
    }

    override fun onUpdateSelection(
        oldSelStart: Int,
        oldSelEnd: Int,
        newSelStart: Int,
        newSelEnd: Int,
        candidatesStart: Int,
        candidatesEnd: Int,
    ) {
        super.onUpdateSelection(oldSelStart, oldSelEnd, newSelStart, newSelEnd, candidatesStart, candidatesEnd)
        refreshSuggestions()
    }

    private fun syncIfNeeded() {
        val now = System.currentTimeMillis()
        if (vault.listAll().isNotEmpty() && (now - lastSyncMs) < 60_000L) return
        val saved = authStore.loadSession() ?: return
        lastSyncMs = now
        serviceScope.launch {
            try {
                val refreshed = api.refreshSession(saved)
                authStore.saveSession(refreshed)
                api.syncClips(vault)
                refreshSuggestions()
            } catch (_: Exception) {
            }
        }
    }

    override fun onCreateInputView(): View {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.parseColor("#0B0D14"))
            setPadding(8, 10, 8, 18)
        }

        // Top Meme Suggestion Strip
        val scroller = HorizontalScrollView(this).apply {
            isHorizontalScrollBarEnabled = false
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                164,
            )
        }
        suggestionRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(6, 4, 6, 8)
        }
        scroller.addView(suggestionRow)
        root.addView(scroller)

        keysContainer = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
        }
        root.addView(keysContainer)

        renderKeys()
        refreshSuggestions()
        return root
    }

    private fun renderKeys() {
        if (!::keysContainer.isInitialized) return
        keysContainer.removeAllViews()
        val activeRows = if (isSymbols) symbolRows else alphaRows

        for (row in activeRows) {
            val rowLayout = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER
                layoutParams = LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT,
                ).apply { topMargin = 8 }
            }
            for (key in row) {
                val weight = when (key) {
                    "SPACE" -> 3.6f
                    "ENTER", "CAPS", "DEL", "SYM", "ABC" -> 1.45f
                    "GLOBE" -> 1.2f
                    else -> 1f
                }
                val isAction = key in listOf("CAPS", "DEL", "GLOBE", "ENTER", "SYM", "ABC")
                val btn = Button(this).apply {
                    text = when (key) {
                        "CAPS" -> if (isCaps) "⬆" else "⇧"
                        "DEL" -> "⌫"
                        "GLOBE" -> "🌐"
                        "SPACE" -> "space"
                        "ENTER" -> "↵"
                        "SYM" -> "?123"
                        "ABC" -> "ABC"
                        else -> if (isCaps && key.length == 1) key.uppercase() else key
                    }
                    setTextColor(Color.WHITE)
                    textSize = if (key in listOf("SYM", "ABC", "SPACE")) 13f else 16f
                    isAllCaps = false
                    setPadding(0, 0, 0, 0)
                    background = GradientDrawable().apply {
                        val bg = when {
                            key == "ENTER" -> "#7C3AED"
                            isAction -> "#222738"
                            else -> "#161925"
                        }
                        setColor(Color.parseColor(bg))
                        cornerRadius = 18f
                    }
                    layoutParams = LinearLayout.LayoutParams(0, 118, weight).apply {
                        marginStart = 4
                        marginEnd = 4
                    }
                    setOnClickListener { handleKey(key) }
                }
                rowLayout.addView(btn)
            }
            keysContainer.addView(rowLayout)
        }
    }

    private fun handleKey(key: String) {
        val ic = currentInputConnection ?: return
        when (key) {
            "CAPS" -> {
                isCaps = !isCaps
                renderKeys()
            }
            "SYM", "ABC" -> {
                isSymbols = !isSymbols
                renderKeys()
            }
            "DEL" -> {
                ic.deleteSurroundingText(1, 0)
                refreshSuggestions()
            }
            "SPACE" -> {
                ic.commitText(" ", 1)
                refreshSuggestions()
            }
            "ENTER" -> {
                ic.commitText("\n", 1)
                refreshSuggestions()
            }
            "GLOBE" -> {
                val imm = getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager
                imm.showInputMethodPicker()
            }
            else -> {
                val ch = if (!isSymbols && isCaps) key.uppercase() else key
                ic.commitText(ch, 1)
                if (isCaps) {
                    isCaps = false
                    renderKeys()
                }
                refreshSuggestions()
            }
        }
    }

    private fun getCurrentTypedWord(): String {
        val ic = currentInputConnection ?: return ""
        val before = ic.getTextBeforeCursor(40, 0)?.toString() ?: return ""
        if (before.isEmpty() || before.last().isWhitespace()) return ""
        val token = before.takeLastWhile { !it.isWhitespace() }
        return token.trimStart(';', '/', '@')
    }

    private fun refreshSuggestions() {
        if (!::suggestionRow.isInitialized) return
        suggestionRow.removeAllViews()
        val query = getCurrentTypedWord()
        val clips = if (query.isNotEmpty()) {
            vault.searchByKeyword(query, limit = 10)
        } else {
            vault.listAll().take(10)
        }

        if (clips.isEmpty()) {
            val hint = TextView(this).apply {
                text = if (query.isEmpty()) {
                    "No stored memes yet — open ClipKey app to add memes, or tap to sync ↻"
                } else {
                    "No meme matching \"$query\" — tap ↻ to sync"
                }
                setTextColor(Color.parseColor("#9CA3AF"))
                textSize = 12f
                setPadding(18, 12, 18, 12)
                setOnClickListener {
                    lastSyncMs = 0L
                    syncIfNeeded()
                }
            }
            suggestionRow.addView(hint)
            return
        }

        for (clip in clips) {
            suggestionRow.addView(buildSuggestionChip(clip, query.length))
        }
    }

    private fun decodeClipThumbnail(clip: LocalClip): android.graphics.Bitmap? {
        val thumbPath = clip.localThumbPath
        if (thumbPath != null && File(thumbPath).exists()) {
            return BitmapFactory.decodeFile(thumbPath)
        }
        val mediaPath = clip.localMediaPath ?: return null
        val file = File(mediaPath)
        if (!file.exists()) return null
        return if (clip.mediaType == "video") {
            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    ThumbnailUtils.createVideoThumbnail(file, Size(120, 120), null)
                } else {
                    @Suppress("DEPRECATION")
                    ThumbnailUtils.createVideoThumbnail(file.absolutePath, MediaStore.Images.Thumbnails.MINI_KIND)
                }
            } catch (_: Exception) {
                null
            }
        } else if (clip.mediaType in listOf("image", "gif")) {
            BitmapFactory.decodeFile(file.absolutePath)
        } else {
            null
        }
    }

    private fun buildSuggestionChip(clip: LocalClip, typedLen: Int): View {
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(14, 10, 16, 10)
            background = GradientDrawable().apply {
                setColor(Color.parseColor("#161925"))
                setStroke(2, Color.parseColor("#7C3AED"))
                cornerRadius = 22f
            }
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                138,
            ).apply { marginEnd = 10 }
            setOnClickListener {
                MediaCommitHelper.sendClip(
                    context = this@ClipKeyImeService,
                    inputConnection = currentInputConnection,
                    editorInfo = currentInputEditorInfo,
                    clip = clip,
                    typedWordLength = typedLen,
                )
                refreshSuggestions()
            }
        }

        val bmp = decodeClipThumbnail(clip)
        if (bmp != null) {
            val img = ImageView(this).apply {
                setImageBitmap(bmp)
                scaleType = ImageView.ScaleType.CENTER_CROP
                layoutParams = LinearLayout.LayoutParams(98, 98).apply { marginEnd = 10 }
            }
            card.addView(img)
        }

        val badge = if (clip.mediaType == "video" && clip.durationMs != null) {
            val s = clip.durationMs / 1000.0
            "${String.format("%.1f", s)}s${if (clip.hasAudio) " 🔊" else ""}"
        } else {
            clip.mediaType.uppercase()
        }

        val label = TextView(this).apply {
            text = "${clip.title}\n$badge"
            setTextColor(Color.WHITE)
            textSize = 12f
        }
        card.addView(label)
        return card
    }
}
