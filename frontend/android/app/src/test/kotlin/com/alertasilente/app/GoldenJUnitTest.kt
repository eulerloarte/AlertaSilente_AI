package com.alertasilente.app

import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Misma comprobación que `GoldenRunner`, ejecutable con `./gradlew testDebugUnitTest` (JVM, sin dispositivo). */
class GoldenJUnitTest {
    private val golden = listOf("../golden/engine_golden.txt", "../../golden/engine_golden.txt",
        "android/golden/engine_golden.txt").map { File(it) }.first { it.exists() }

    @Test
    fun kotlinEngineMatchesPythonEngine() {
        val (errors, steps) = GoldenRunner.run(golden)
        assertEquals(errors.joinToString("\n"), 0, errors.size)
        assertTrue("Debe comprobar cientos de pasos", steps > 500)
    }

    @Test
    fun thresholdAndConsensusManualExamples() {
        assertEquals(0.55, EngineSettings(sensitivity = 0.0).thresholdFor(0.35), 1e-12)
        assertEquals(0.15, EngineSettings(sensitivity = 1.0).thresholdFor(0.35), 1e-12)
        val c = TemporalConsensus(3)
        val counts = listOf(false, true, false, true, true, false).map { c.update(it) }
        assertEquals(listOf(0, 1, 1, 2, 2, 2), counts)
        val gate = CooldownGate()
        assertTrue(gate.ready("x", 0.0, 8.0)); gate.mark("x", 0.0)
        assertTrue(!gate.ready("x", 7.9, 8.0)); assertTrue(gate.ready("x", 8.0, 8.0))
    }
}
