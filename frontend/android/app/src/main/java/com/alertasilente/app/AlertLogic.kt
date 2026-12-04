package com.alertasilente.app

/**
 * Lógica de alertas en Kotlin PURO (sin dependencias de Android ni de TensorFlow).
 * Es la misma lógica que `alertasilente/alert_engine.py`:
 *   A4 umbral con sensibilidad · A5 consenso k-de-n · A6 prioridad/orden · A7 enfriamiento ·
 *   A11 exclusión por clase rival (edición 3).
 * La equivalencia con Python se comprueba con `android/golden/engine_golden.txt` (ver GoldenTest.kt).
 * Se usa Double y segundos para que las comparaciones coincidan con Python.
 * Las reglas de `DefaultRules` se generan desde `alertasilente/config.py` (una sola fuente de verdad).
 */
enum class Priority(val level: Int, val label: String, val vibration: LongArray) {
    LOW(1, "Baja", longArrayOf(0, 200)),
    NORMAL(2, "Normal", longArrayOf(0, 300, 200, 300)),
    HIGH(3, "Alta", longArrayOf(0, 500, 200, 500, 200, 500)),
    CRITICAL(4, "Crítica", longArrayOf(0, 800, 200, 800, 200, 800, 200, 800));

    companion object {
        fun parse(level: Int): Priority? = values().firstOrNull { it.level == level }
    }
}

data class AlertRule(
    val key: String, val title: String, val message: String,
    val labels: List<String>, val priority: Priority,
    val minConfidence: Double, val cooldownS: Double,
    val confirmWindows: Int? = null,
    val rivals: List<String> = emptyList(),
    val defaultOn: Boolean = true,
)

data class DetectedAlert(val rule: AlertRule, val confidence: Double, val repeats: Int, val priority: Priority)

/** Preferencias que afectan a la decisión (las de presentación van en SettingsStore). */
data class EngineSettings(
    val sensitivity: Double = 0.5,
    val confirmK: Int = 2,
    val confirmN: Int = 3,
    val disabled: Set<String> = DefaultRules.defaultOff,
    val priorityOverrides: Map<String, Int> = emptyMap(),
    /** A14 · cuánto sube el umbral de cada sonido por lo aprendido del hogar (0 .. 0,15). */
    val thresholdOffsets: Map<String, Double> = emptyMap(),
) {
    /** A4 · umbral = min + (0.5 - sensibilidad) * 0.4 + ajuste aprendido (A14), recortado a [0.05, 0.95]. */
    fun thresholdFor(minConfidence: Double, key: String? = null): Double =
        (minConfidence + (0.5 - sensitivity) * 0.4 + (key?.let { thresholdOffsets[it] } ?: 0.0)).coerceIn(0.05, 0.95)

    fun priorityFor(rule: AlertRule): Priority =
        priorityOverrides[rule.key]?.let { Priority.parse(it) } ?: rule.priority

    fun isEnabled(key: String) = key !in disabled
}

/** A11 · la ventana no cuenta si una clase rival suena al menos RIVAL_RATIO veces lo que la regla. */
const val RIVAL_RATIO = 0.6

fun rivalBlocks(confidence: Double, rival: Double, ratio: Double = RIVAL_RATIO): Boolean =
    confidence > 0.0 && rival > 0.0 && rival >= ratio * confidence

object DefaultRules {
    val all: List<AlertRule> = listOf(
        AlertRule("doorbell", "Timbre", "Alguien podría estar tocando el timbre",
            listOf("Doorbell", "Ding-dong"),
            Priority.NORMAL, 0.35, 8.0, confirmWindows = null,
            rivals = listOf("Church bell", "Change ringing (campanology)"), defaultOn = true),
        AlertRule("knock", "Golpes en la puerta", "Alguien podría estar golpeando la puerta",
            listOf("Knock"),
            Priority.NORMAL, 0.25, 8.0, confirmWindows = null,
            rivals = listOf("Walk, footsteps"), defaultOn = true),
        AlertRule("siren", "Sirena", "Se detecta una sirena cercana",
            listOf("Siren", "Civil defense siren", "Emergency vehicle", "Police car (siren)", "Ambulance (siren)", "Fire engine, fire truck (siren)"),
            Priority.HIGH, 0.6, 6.0, confirmWindows = null,
            rivals = listOf("Vehicle horn, car horn, honking", "Air horn, truck horn"), defaultOn = true),
        AlertRule("fire_alarm", "Alarma de incendio", "Posible alarma de incendio o humo",
            listOf("Smoke detector, smoke alarm", "Fire alarm"),
            Priority.CRITICAL, 0.3, 5.0, confirmWindows = null,
            rivals = listOf("Alarm clock"), defaultOn = true),
        AlertRule("alarm", "Alarma / despertador", "Suena una alarma o un despertador",
            listOf("Alarm", "Alarm clock", "Buzzer", "Car alarm"),
            Priority.HIGH, 0.3, 8.0, confirmWindows = null,
            rivals = listOf("Siren", "Civil defense siren", "Emergency vehicle", "Police car (siren)", "Ambulance (siren)", "Fire engine, fire truck (siren)", "Insect", "Cricket"), defaultOn = true),
        AlertRule("baby_cry", "Llanto de bebé", "Se escucha el llanto de un bebé",
            listOf("Baby cry, infant cry", "Crying, sobbing"),
            Priority.HIGH, 0.3, 10.0, confirmWindows = null,
            rivals = listOf("Cat", "Meow", "Caterwaul"), defaultOn = true),
        AlertRule("dog_bark", "Ladrido", "Un perro está ladrando",
            listOf("Bark", "Dog", "Yip", "Howl"),
            Priority.LOW, 0.6, 15.0, confirmWindows = null,
            rivals = listOf("Chicken, rooster", "Crowing, cock-a-doodle-doo", "Pig", "Cat", "Meow"), defaultOn = true),
        AlertRule("phone", "Teléfono", "Suena un teléfono",
            listOf("Telephone bell ringing", "Ringtone", "Telephone"),
            Priority.NORMAL, 0.4, 8.0, confirmWindows = null,
            rivals = listOf("Alarm clock", "Alarm"), defaultOn = true),
        AlertRule("glass_break", "Vidrio roto", "Se detectó un vidrio rompiéndose",
            listOf("Shatter", "Glass", "Breaking"),
            Priority.HIGH, 0.3, 10.0, confirmWindows = 1,
            rivals = listOf("Liquid", "Pour", "Fill (with liquid)", "Drip", "Water", "Water tap, faucet", "Toilet flush", "Splash, splatter"), defaultOn = true),
        AlertRule("car_horn", "Bocina de auto", "Se escucha una bocina de vehículo",
            listOf("Vehicle horn, car horn, honking", "Air horn, truck horn", "Toot"),
            Priority.NORMAL, 0.25, 8.0, confirmWindows = null,
            rivals = listOf("Siren", "Civil defense siren", "Emergency vehicle", "Police car (siren)", "Ambulance (siren)", "Fire engine, fire truck (siren)"), defaultOn = true),
        AlertRule("explosion", "Explosión o disparo", "Se escuchó una explosión, un disparo o pirotecnia",
            listOf("Explosion", "Gunshot, gunfire", "Machine gun", "Artillery fire", "Fireworks", "Firecracker"),
            Priority.HIGH, 0.75, 10.0, confirmWindows = 1,
            rivals = listOf("Thunder", "Thunderstorm", "Cap gun"), defaultOn = true),
        AlertRule("scream", "Grito o pedido de ayuda", "Alguien está gritando cerca",
            listOf("Screaming", "Shout", "Yell", "Children shouting", "Bellow"),
            Priority.HIGH, 0.45, 10.0, confirmWindows = null,
            rivals = listOf("Laughter", "Belly laugh", "Cheering"), defaultOn = true),
        AlertRule("water", "Agua corriendo", "Parece que hay un caño o una ducha abiertos",
            listOf("Water tap, faucet", "Sink (filling or washing)", "Bathtub (filling or washing)"),
            Priority.NORMAL, 0.25, 30.0, confirmWindows = 3,
            rivals = listOf("Toilet flush", "Rain", "Rain on surface", "Toothbrush", "Electric toothbrush"), defaultOn = true),
        AlertRule("boiling", "Olla o tetera hirviendo", "Algo está hirviendo o silba la tetera",
            listOf("Boiling", "Steam whistle"),
            Priority.NORMAL, 0.4, 30.0, confirmWindows = 3,
            rivals = listOf(), defaultOn = true),
        AlertRule("appliance", "Pitido de electrodoméstico", "Un microondas u otro aparato terminó (pitido)",
            listOf("Microwave oven", "Beep, bleep"),
            Priority.LOW, 0.45, 20.0, confirmWindows = null,
            rivals = listOf("Alarm clock", "Alarm", "Smoke detector, smoke alarm", "Fire alarm", "Reversing beeps"), defaultOn = true),
        AlertRule("reversing", "Vehículo retrocediendo", "Un vehículo está dando marcha atrás cerca",
            listOf("Reversing beeps"),
            Priority.NORMAL, 0.4, 15.0, confirmWindows = null,
            rivals = listOf(), defaultOn = true),
        AlertRule("thunder", "Tormenta o trueno", "Hay truenos cerca",
            listOf("Thunder", "Thunderstorm"),
            Priority.LOW, 0.55, 60.0, confirmWindows = null,
            rivals = listOf(), defaultOn = false),
        AlertRule("cat", "Maullido", "Un gato está maullando",
            listOf("Cat", "Meow", "Caterwaul"),
            Priority.LOW, 0.75, 20.0, confirmWindows = null,
            rivals = listOf(), defaultOn = false),
        AlertRule("fire", "Crepitar de fuego (experimental)", "Posible fuego crepitando: comprueba con la vista",
            listOf("Fire", "Crackle"),
            Priority.HIGH, 0.15, 20.0, confirmWindows = 3,
            rivals = listOf("Crumpling, crinkling", "Typing", "Rain", "Frying (food)", "Fireworks", "Explosion"), defaultOn = false),
        AlertRule("speech", "Alguien está hablando", "Una persona habla cerca de ti",
            listOf("Speech", "Child speech, kid speaking", "Conversation", "Narration, monologue"),
            Priority.LOW, 0.85, 30.0, confirmWindows = 3,
            rivals = listOf(), defaultOn = false),
    )
    val defaultOff: Set<String> get() = all.filter { !it.defaultOn }.map { it.key }.toSet()
}

/** A5 · se confirma si hubo al menos k aciertos en las últimas n ventanas (cola circular). */
class TemporalConsensus(n: Int) {
    private val history = ArrayDeque<Boolean>()
    var n: Int = maxOf(1, n)
        private set

    fun resize(newN: Int) {
        n = maxOf(1, newN)
        while (history.size > n) history.removeFirst()
    }

    fun update(hit: Boolean): Int {
        history.addLast(hit)
        if (history.size > n) history.removeFirst()
        return history.count { it }
    }

    fun reset() = history.clear()
}

/** A7 · tras avisar, la categoría se silencia `cooldownS` segundos; cuenta los avisos suprimidos. */
class CooldownGate {
    private val last = HashMap<String, Double>()
    private val suppressed = HashMap<String, Int>()

    fun ready(key: String, now: Double, cooldownS: Double): Boolean {
        val l = last[key]
        return l == null || (now - l) >= cooldownS
    }

    fun mark(key: String, now: Double): Int {
        last[key] = now
        return suppressed.remove(key) ?: 0
    }

    fun suppress(key: String) {
        suppressed[key] = (suppressed[key] ?: 0) + 1
    }
}

/** A6 · las críticas avisan de inmediato; las demás exigen k aciertos (o el k propio de la regla). */
fun requiredHits(priority: Priority, ruleK: Int?, defaultK: Int): Int =
    if (priority.level >= Priority.CRITICAL.level) 1 else (ruleK ?: defaultK)

class AlertEngine(
    var settings: EngineSettings = EngineSettings(),
    private val rules: List<AlertRule> = DefaultRules.all,
) {
    private val consensus = LinkedHashMap<String, TemporalConsensus>()
    private val gate = CooldownGate()

    private fun historyLen() = maxOf(settings.confirmN, settings.confirmK)

    /** Mayor puntaje entre unas etiquetas (comparación sin distinguir mayúsculas). */
    private fun bestOf(labels: List<String>, scores: Map<String, Double>): Double {
        var best = 0.0
        for ((label, score) in scores) {
            if (labels.any { it.equals(label, ignoreCase = true) } && score > best) best = score
        }
        return best
    }

    /** Procesa una ventana. `scores`: etiqueta de YAMNet -> puntaje. `now`: segundos (reloj monótono). */
    fun process(scores: Map<String, Double>, now: Double): List<DetectedAlert> {
        val s = settings
        val observed = LinkedHashMap<String, Triple<AlertRule, Double, Boolean>>()
        for (rule in rules) {
            if (!s.isEnabled(rule.key)) continue
            val conf = bestOf(rule.labels, scores)
            val rival = if (rule.rivals.isEmpty()) 0.0 else bestOf(rule.rivals, scores)
            val hit = conf >= s.thresholdFor(rule.minConfidence, rule.key) && !rivalBlocks(conf, rival)
            observed[rule.key] = Triple(rule, conf, hit)
        }
        val keys = observed.keys.toList() + consensus.keys.filter { it !in observed }.sorted()
        val n = historyLen()
        val alerts = ArrayList<DetectedAlert>()
        for (key in keys) {
            val obs = observed[key]
            val hit = obs?.third ?: false
            val cons = consensus.getOrPut(key) { TemporalConsensus(n) }
            cons.resize(n)
            val hitsNow = cons.update(hit)
            if (obs == null || !hit) continue
            val rule = obs.first
            val priority = s.priorityFor(rule)
            if (hitsNow < requiredHits(priority, rule.confirmWindows, s.confirmK)) continue
            if (!gate.ready(key, now, rule.cooldownS)) {
                gate.suppress(key)
                continue
            }
            val repeats = 1 + gate.mark(key, now)
            cons.reset()
            alerts += DetectedAlert(rule, obs.second, repeats, priority)
        }
        // A6 · mayor prioridad primero; a igualdad, mayor confianza (orden estable).
        return alerts.sortedWith(compareByDescending<DetectedAlert> { it.priority.level }.thenByDescending { it.confidence })
    }
}
