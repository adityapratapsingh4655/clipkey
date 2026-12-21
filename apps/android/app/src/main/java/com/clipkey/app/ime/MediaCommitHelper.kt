package com.clipkey.app.ime

import android.content.ClipDescription
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputConnection
import androidx.core.content.FileProvider
import androidx.core.view.inputmethod.EditorInfoCompat
import androidx.core.view.inputmethod.InputConnectionCompat
import androidx.core.view.inputmethod.InputContentInfoCompat
import com.clipkey.app.data.LocalClip
import java.io.File

object MediaCommitHelper {

    fun acceptsMime(editorInfo: EditorInfo?, mime: String): Boolean {
        if (editorInfo == null) return false
        val mimes = EditorInfoCompat.getContentMimeTypes(editorInfo)
        return mimes.any { ClipDescription.compareMimeTypes(mime, it) }
    }

    fun sendClip(
        context: Context,
        inputConnection: InputConnection?,
        editorInfo: EditorInfo?,
        clip: LocalClip,
        typedWordLength: Int,
    ) {
        if (inputConnection != null && typedWordLength > 0) {
            inputConnection.deleteSurroundingText(typedWordLength, 0)
        }

        if (clip.mediaType == "text") {
            val text = clip.textContent ?: clip.title
            inputConnection?.commitText(text, 1)
            return
        }

        val path = clip.localMediaPath ?: return
        val file = File(path)
        if (!file.exists()) return

        val uri: Uri = FileProvider.getUriForFile(
            context,
            "${context.packageName}.fileprovider",
            file,
        )
        val mime = clip.mimeType ?: when (clip.mediaType) {
            "video" -> "video/mp4"
            "gif" -> "image/gif"
            else -> "image/jpeg"
        }

        if (inputConnection != null && editorInfo != null && acceptsMime(editorInfo, mime)) {
            val infoCompat = InputContentInfoCompat(
                uri,
                ClipDescription(clip.title, arrayOf(mime)),
                null,
            )
            val flags = InputConnectionCompat.INPUT_CONTENT_GRANT_READ_URI_PERMISSION
            val ok = InputConnectionCompat.commitContent(inputConnection, editorInfo, infoCompat, flags, null)
            if (ok) return
        }

        // Fallback for WhatsApp / Instagram DM video/mp4 or apps that reject commitContent:
        // Targeted ACTION_SEND straight to the currently active chat package.
        val shareIntent = Intent(Intent.ACTION_SEND).apply {
            type = mime
            putExtra(Intent.EXTRA_STREAM, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
            val pkg = editorInfo?.packageName
            if (!pkg.isNullOrBlank()) {
                setPackage(pkg)
            }
        }
        try {
            context.startActivity(shareIntent)
        } catch (_: Exception) {
            val chooser = Intent.createChooser(
                Intent(Intent.ACTION_SEND).apply {
                    type = mime
                    putExtra(Intent.EXTRA_STREAM, uri)
                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                },
                "Send ${clip.title}",
            ).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(chooser)
        }
    }
}
