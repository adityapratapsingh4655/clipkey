package com.clipkey.app

import com.clipkey.app.media.VideoTrimmerHelper
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ClipKeyUnitTests {
    @Test
    fun clampWindowEnforcesMax10Seconds() {
        val (s1, e1) = VideoTrimmerHelper.clampWindow(2_000L, 25_000L)
        assertEquals(2_000L, s1)
        assertEquals(12_000L, e1)
        assertTrue(e1 - s1 <= VideoTrimmerHelper.MAX_DURATION_MS)

        val (s2, e2) = VideoTrimmerHelper.clampWindow(-500L, 4_000L)
        assertEquals(0L, s2)
        assertEquals(4_000L, e2)
    }
}
