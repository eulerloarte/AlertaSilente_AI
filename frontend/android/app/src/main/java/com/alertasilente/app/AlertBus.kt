package com.alertasilente.app

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/** Estado compartido entre el servicio y la pantalla (mismo proceso): micrófono y última alerta. */
object AlertBus {
    data class Shown(val title: String, val message: String, val priority: String, val confidence: Int,
                     val timeMs: Long)

    private val _listening = MutableStateFlow(false)
    private val _last = MutableStateFlow<Shown?>(null)
    private val _error = MutableStateFlow<String?>(null)

    val listening: StateFlow<Boolean> get() = _listening
    val last: StateFlow<Shown?> get() = _last
    val error: StateFlow<String?> get() = _error

    fun setListening(on: Boolean) { _listening.value = on }
    fun setError(message: String?) { _error.value = message }
    fun publish(alert: DetectedAlert, nowMs: Long = System.currentTimeMillis()) {
        _last.value = Shown(alert.rule.title, alert.rule.message, alert.priority.label,
            (alert.confidence * 100).toInt(), nowMs)
    }
}
