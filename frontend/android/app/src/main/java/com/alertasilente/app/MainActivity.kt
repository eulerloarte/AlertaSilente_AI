package com.alertasilente.app

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.text.format.DateFormat
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.SeekBar
import android.widget.Switch
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.launch
import java.util.Date

/**
 * Pantalla sin XML: estado del micrófono (siempre escrito), iniciar/detener, última alerta con texto y
 * prioridad escrita, y ajustes de sensibilidad, vibración y destello.
 */
class MainActivity : AppCompatActivity() {
    private lateinit var store: SettingsStore

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = SettingsStore(this)
        val status = TextView(this).apply { textSize = 26f; gravity = Gravity.CENTER; contentDescription = "Estado del micrófono" }
        val last = TextView(this).apply { textSize = 22f; gravity = Gravity.CENTER; setPadding(0, 32, 0, 32); contentDescription = "Última alerta" }
        val error = TextView(this).apply { textSize = 18f; setTextColor(0xFF7B241C.toInt()); visibility = View.GONE }
        val start = Button(this).apply { text = "Iniciar monitoreo"; textSize = 20f }
        val stop = Button(this).apply { text = "Detener y apagar micrófono"; textSize = 20f }
        val vib = Switch(this).apply { text = "Vibración"; isChecked = store.vibrationEnabled; textSize = 18f }
        val flash = Switch(this).apply { text = "Destello de linterna"; isChecked = store.flashEnabled; textSize = 18f }
        val sensLabel = TextView(this).apply { textSize = 18f }
        val sens = SeekBar(this).apply { max = 100; progress = (store.sensitivity * 100).toInt(); contentDescription = "Sensibilidad" }
        fun updateSensLabel() { sensLabel.text = "Sensibilidad: ${sens.progress} % (más alto = más avisos)" }
        updateSensLabel()

        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL; setPadding(48, 96, 48, 48)
            listOf(status, last, error, start, stop, vib, flash, sensLabel, sens).forEach { addView(it) }
        })

        vib.setOnCheckedChangeListener { _, on -> store.vibrationEnabled = on }
        flash.setOnCheckedChangeListener { _, on -> store.flashEnabled = on }
        sens.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(s: SeekBar?, p: Int, fromUser: Boolean) {
                store.sensitivity = p / 100.0; updateSensLabel()
            }
            override fun onStartTrackingTouch(s: SeekBar?) {}
            override fun onStopTrackingTouch(s: SeekBar?) {}
        })
        start.setOnClickListener {
            if (hasPermissions()) {
                ContextCompat.startForegroundService(this, Intent(this, SoundMonitorService::class.java))
            } else requestPermissions()
        }
        stop.setOnClickListener { stopService(Intent(this, SoundMonitorService::class.java)) }

        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                combine(AlertBus.listening, AlertBus.last, AlertBus.error) { l, a, e -> Triple(l, a, e) }
                    .collect { (listening, alert, err) ->
                        status.text = if (listening) "Micrófono ACTIVO (escuchando)" else "Micrófono APAGADO"
                        last.text = alert?.let {
                            "${it.title}\n${it.message}\nPrioridad: ${it.priority} - ${it.confidence} %\n" +
                                DateFormat.format("HH:mm:ss", Date(it.timeMs))
                        } ?: "Sin alertas todavía"
                        error.visibility = if (err == null) View.GONE else View.VISIBLE
                        error.text = err?.let { "Aviso: $it" } ?: ""
                    }
            }
        }
    }

    private fun needed(): Array<String> = buildList {
        add(Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= 33) add(Manifest.permission.POST_NOTIFICATIONS)
    }.toTypedArray()

    private fun hasPermissions() = needed().all {
        ContextCompat.checkSelfPermission(this, it) == PackageManager.PERMISSION_GRANTED
    }

    private fun requestPermissions() = ActivityCompat.requestPermissions(this, needed(), 1)
}
