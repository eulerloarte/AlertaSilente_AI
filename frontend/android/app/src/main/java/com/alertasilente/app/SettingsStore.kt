package com.alertasilente.app

import android.content.Context

/** Preferencias de la persona (SharedPreferences, solo en el dispositivo). Nunca se guarda audio. */
class SettingsStore(ctx: Context) {
    private val prefs = ctx.getSharedPreferences("alertasilente", Context.MODE_PRIVATE)

    var sensitivity: Double
        get() = prefs.getFloat(KEY_SENS, 0.5f).toDouble().coerceIn(0.0, 1.0)
        set(v) = prefs.edit().putFloat(KEY_SENS, v.coerceIn(0.0, 1.0).toFloat()).apply()

    var vibrationEnabled: Boolean
        get() = prefs.getBoolean(KEY_VIB, true)
        set(v) = prefs.edit().putBoolean(KEY_VIB, v).apply()

    var flashEnabled: Boolean
        get() = prefs.getBoolean(KEY_FLASH, true)
        set(v) = prefs.edit().putBoolean(KEY_FLASH, v).apply()

    fun historyOnly(key: String): Boolean {
        val off = org.json.JSONObject(prefs.getString("webSettings","{}") ?: "{}").optJSONArray("historyOnly") ?: return false
        return (0 until off.length()).any { off.optString(it) == key }
    }
    fun engineSettings(): EngineSettings {
        val data = org.json.JSONObject(prefs.getString("webSettings", "{}") ?: "{}")
        // Sin ajustes de la web todavía: las categorías experimentales vienen apagadas (igual que en Python y JS).
        val off = data.optJSONArray("disabled") ?: return EngineSettings(sensitivity,
            data.optInt("confirmK", 2), data.optInt("confirmN", 3), DefaultRules.defaultOff)
        val prio = data.optJSONObject("priorityOverrides")
        val offs = data.optJSONObject("thresholdOffsets")     // A14 · lo aprendido en el teléfono (0 .. 0,15)
        return EngineSettings(sensitivity, data.optInt("confirmK", 2), data.optInt("confirmN", 3),
            (0 until (off?.length() ?: 0)).map { off!!.getString(it) }.toSet(),
            prio?.keys()?.asSequence()?.associateWith { prio.getInt(it) } ?: emptyMap(),
            offs?.keys()?.asSequence()?.associateWith { offs.getDouble(it).coerceIn(0.0, 0.15) } ?: emptyMap())
    }

    companion object {
        private const val KEY_SENS = "sensitivity"
        private const val KEY_VIB = "vibration"
        private const val KEY_FLASH = "flash"
    }
}
