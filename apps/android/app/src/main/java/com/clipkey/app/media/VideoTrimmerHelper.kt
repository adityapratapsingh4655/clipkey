package com.clipkey.app.media

import android.content.Context
import android.net.Uri
import androidx.media3.common.MediaItem
import androidx.media3.common.MimeTypes
import androidx.media3.transformer.Composition
import androidx.media3.transformer.EditedMediaItem
import androidx.media3.transformer.ExportException
import androidx.media3.transformer.ExportResult
import androidx.media3.transformer.Transformer
import kotlinx.coroutines.suspendCancellableCoroutine
import java.io.File
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

object VideoTrimmerHelper {
    const val MAX_DURATION_MS = 10_000L

    fun clampWindow(startMs: Long, endMs: Long): Pair<Long, Long> {
        val safeStart = maxOf(0L, startMs)
        val safeEnd = minOf(maxOf(safeStart + 500L, endMs), safeStart + MAX_DURATION_MS)
        return safeStart to safeEnd
    }

    suspend fun trimToMax10Seconds(
        context: Context,
        sourceUri: Uri,
        startMs: Long,
        endMs: Long,
        outputFile: File,
    ): File = suspendCancellableCoroutine { cont ->
        val (safeStart, safeEnd) = clampWindow(startMs, endMs)
        val mediaItem = MediaItem.Builder()
            .setUri(sourceUri)
            .setClippingConfiguration(
                MediaItem.ClippingConfiguration.Builder()
                    .setStartPositionMs(safeStart)
                    .setEndPositionMs(safeEnd)
                    .build(),
            )
            .build()

        val editedItem = EditedMediaItem.Builder(mediaItem)
            .setRemoveAudio(false)
            .build()

        val transformer = Transformer.Builder(context)
            .setVideoMimeType(MimeTypes.VIDEO_H264)
            .setAudioMimeType(MimeTypes.AUDIO_AAC)
            .addListener(
                object : Transformer.Listener {
                    override fun onCompleted(composition: Composition, exportResult: ExportResult) {
                        if (cont.isActive) cont.resume(outputFile)
                    }

                    override fun onError(
                        composition: Composition,
                        exportResult: ExportResult,
                        exportException: ExportException,
                    ) {
                        if (cont.isActive) cont.resumeWithException(exportException)
                    }
                },
            )
            .build()

        transformer.start(editedItem, outputFile.absolutePath)
        cont.invokeOnCancellation { transformer.cancel() }
    }
}
