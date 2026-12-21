package com.clipkey.app.ime

import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.inputmethodservice.InputMethodService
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
import com.clipkey.app.data.LocalClip
import com.clipkey.app.data.LocalVaultStore

class ClipKeyImeService : InputMethodService() {

    private lateinit var vault: LocalVaultStore
    private lateinit var suggestionRow: LinearLayout
    private val wordBuffer = StringBuilder()
    private var isCaps = false

    private val rows = listOf(
        listOf("q", "w", "e", "r", "t", "y", "u", "i", "o", "p"),
        listOf("a", "s", "d", "f", "g", "h", "j", "k", "l"),
        listOf("CAPS", "z", "x", "c", "v", "b", "n", "m", "DEL"),
        listOf("GLOBE", "SPACE", "ENTER"),
    )

    override fun onCreate() {
        super.onCreate()
        vault = LocalVaultStore(this)
    }

    override fun onStartInputView(info: EditorInfo?, restarting: Boolean) {
        super.onStartInputView(info, restarting)
        wordBuffer.clear()
        refreshSuggestions()
    }

    override fun onCreateInputView(): View {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.parseColor("#0F1117"))
            setPadding(8, 8, 8, 16)
        }

        // Top Meme Suggestion Strip
        val scroller = HorizontalScrollView(this).apply {
            isHorizontalScrollBarEnabled = false
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                160,
            )
        }
        suggestionRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(4, 4, 4, 8)
        }
        scroller.addView(suggestionRow)
        root.addView(scroller)

        // QWERTY Keys
        for (row in rows) {
            val rowLayout = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER
                layoutParams = LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT,
                ).apply { topMargin = 6 }
            }
            for (key in row) {
                val weight = when (key) {
                    "SPACE" -> 4.2f
                    "ENTER", "CAPS", "DEL", "GLOBE" -> 1.5f
                    else -> 1f
                }
                val btn = Button(this).apply {
                    text = when (key) {
                        "CAPS" -> "⇧"
                        "DEL" -> "⌫"
                        "GLOBE" -> "🌐"
                        "SPACE" -> "space"
                        "ENTER" -> "↵"
                        else -> key
                    }
                    setTextColor(Color.WHITE)
                    textSize = 15f
                    isAllCaps = false
                    background = GradientDrawable().apply {
                        setColor(if (key in listOf("CAPS", "DEL", "GLOBE", "ENTER")) Color.parseColor("#252A38") else Color.parseColor("#1A1D27"))
                        cornerRadius = 16f
                    }
                    layoutParams = LinearLayout.LayoutParams(0, 118, weight).apply {
                        marginStart = 4
                        marginEnd = 4
                    }
                    setOnClickListener { handleKey(key) }
                }
                rowLayout.addView(btn)
            }
            root.addView(rowLayout)
        }

        refreshSuggestions()
        return root
    }

    private fun handleKey(key: String) {
        val ic = currentInputConnection ?: return
        when (key) {
            "CAPS" -> isCaps = !isCaps
            "DEL" -> {
                ic.deleteSurroundingText(1, 0)
                if (wordBuffer.isNotEmpty()) wordBuffer.deleteCharAt(wordBuffer.length - 1)
                refreshSuggestions()
            }
            "SPACE" -> {
                ic.commitText(" ", 1)
                wordBuffer.clear()
                refreshSuggestions()
            }
            "ENTER" -> {
                ic.commitText("\n", 1)
                wordBuffer.clear()
                refreshSuggestions()
            }
            "GLOBE" -> {
                val imm = getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager
                imm.showInputMethodPicker()
            }
            else -> {
                val ch = if (isCaps) key.uppercase() else key
                ic.commitText(ch, 1)
                wordBuffer.append(ch)
                if (isCaps) isCaps = false
                refreshSuggestions()
            }
        }
    }

    private fun refreshSuggestions() {
        if (!::suggestionRow.isInitialized) return
        suggestionRow.removeAllViews()
        val query = wordBuffer.toString().trim()
        val clips = if (query.length >= 2) vault.searchByKeyword(query, limit = 8) else emptyList()

        if (clips.isEmpty()) {
            val hint = TextView(this).apply {
                text = if (query.isEmpty()) "Type any saved keyword for 10s memes & photos..." else "No clip matching \"$query\""
                setTextColor(Color.parseColor("#9CA3AF"))
                textSize = 12f
                setPadding(16, 12, 16, 12)
            }
            suggestionRow.addView(hint)
            return
        }

        for (clip in clips) {
            suggestionRow.addView(buildSuggestionChip(clip, query.length))
        }
    }

    private fun buildSuggestionChip(clip: LocalClip, typedLen: Int): View {
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(14, 10, 14, 10)
            background = GradientDrawable().apply {
                setColor(Color.parseColor("#1B1F2C"))
                setStroke(2, Color.parseColor("#7C3AED"))
                cornerRadius = 20f
            }
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                136,
            ).apply { marginEnd = 10 }
            setOnClickListener {
                MediaCommitHelper.sendClip(
                    context = this@ClipKeyImeService,
                    inputConnection = currentInputConnection,
                    editorInfo = currentInputEditorInfo,
                    clip = clip,
                    typedWordLength = typedLen,
                )
                wordBuffer.clear()
                refreshSuggestions()
            }
        }

        val thumbPath = clip.localThumbPath ?: clip.localMediaPath
        if (thumbPath != null && clip.mediaType != "text") {
            val bmp = BitmapFactory.decodeFile(thumbPath)
            if (bmp != null) {
                val img = ImageView(this).apply {
                    setImageBitmap(bmp)
                    scaleType = ImageView.ScaleType.CENTER_CROP
                    layoutParams = LinearLayout.LayoutParams(96, 96).apply { marginEnd = 10 }
                }
                card.addView(img)
            }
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
