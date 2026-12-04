package com.alertasilente.app

import java.io.File
import kotlin.system.exitProcess

/**
 * Prueba de equivalencia Python <-> Kotlin con los vectores de `android/golden/engine_golden.txt`.
 * Kotlin puro: sirve tanto como prueba JUnit (ver GoldenJUnitTest) como programa (`main`) para
 * ejecutarla con kotlinc sin Gradle:
 *    kotlinc AlertLogic.kt GoldenTest.kt -include-runtime -d golden.jar && java -jar golden.jar engine_golden.txt
 */
object GoldenRunner {
    private fun parseScores(text: String): Map<String, Double> =
        if (text == "-") emptyMap()
        else text.split(";").associate { pair ->
            val i = pair.lastIndexOf('=')
            pair.substring(0, i) to pair.substring(i + 1).toDouble()
        }

    private fun render(alerts: List<DetectedAlert>): String =
        if (alerts.isEmpty()) "-"
        else alerts.joinToString(";") { "${it.rule.key}@${fmt(it.confidence)}@${it.repeats}@${it.priority.level}" }

    /** Igual que repr(float) de Python para los valores usados (0.6, 0.3499, 1.0, ...). */
    private fun fmt(x: Double): String = x.toString()

    private fun checkRules(lines: List<String>): List<String> {
        val errors = mutableListOf<String>()
        val expected = lines.filter { it.startsWith("RULE ") }.map { it.removePrefix("RULE ") }
        if (expected.size != DefaultRules.all.size) errors += "Número de reglas distinto: ${expected.size} vs ${DefaultRules.all.size}"
        for ((line, rule) in expected.zip(DefaultRules.all)) {
            val p = line.split("|")
            val ok = p[0] == rule.key && p[1].toInt() == rule.priority.level &&
                p[2].toDouble() == rule.minConfidence && p[3].toDouble() == rule.cooldownS &&
                (if (p[4] == "-") rule.confirmWindows == null else p[4].toInt() == rule.confirmWindows) &&
                p[5].split(";") == rule.labels &&
                (if (p.size > 6 && p[6] != "-") p[6].split(";") else emptyList()) == rule.rivals
            if (!ok) errors += "La regla ${rule.key} no coincide con Python: $line"
        }
        return errors
    }

    /** Devuelve la lista de diferencias (vacía = equivalencia total) y el número de pasos comprobados. */
    fun run(file: File): Pair<List<String>, Int> {
        val lines = file.readLines().filter { it.isNotBlank() && !it.startsWith("#") }
        val errors = checkRules(lines).toMutableList()
        var engine = AlertEngine()
        var caseName = ""
        var steps = 0
        for (line in lines) {
            when {
                line.startsWith("CASE ") -> {
                    val p = line.removePrefix("CASE ").split("|")
                    caseName = p[0]
                    val overrides = if (p[5] == "-") emptyMap() else p[5].split(",").associate {
                        val kv = it.split(":"); kv[0] to kv[1].toInt()
                    }
                    val offsets = if (p.size < 7 || p[6] == "-") emptyMap() else p[6].split(",").associate {
                        val kv = it.split(":"); kv[0] to kv[1].toDouble()
                    }
                    engine = AlertEngine(EngineSettings(
                        sensitivity = p[1].toDouble(), confirmK = p[2].toInt(), confirmN = p[3].toInt(),
                        disabled = if (p[4] == "-") emptySet() else p[4].split(",").toSet(),
                        priorityOverrides = overrides, thresholdOffsets = offsets))
                }
                line.startsWith("STEP ") -> {
                    val p = line.removePrefix("STEP ").split("|")
                    val got = render(engine.process(parseScores(p[1]), p[0].toDouble()))
                    steps++
                    if (got != p[2]) errors += "[$caseName] t=${p[0]}: Python=${p[2]} Kotlin=$got"
                }
            }
        }
        return errors to steps
    }
}

fun main(args: Array<String>) {
    val file = File(args.firstOrNull() ?: "android/golden/engine_golden.txt")
    val (errors, steps) = GoldenRunner.run(file)
    if (errors.isEmpty()) {
        println("OK: $steps pasos idénticos entre Python y Kotlin")
    } else {
        errors.take(20).forEach { println("DIFERENCIA: $it") }
        println("FALLO: ${errors.size} diferencias en $steps pasos")
        exitProcess(1)
    }
}
