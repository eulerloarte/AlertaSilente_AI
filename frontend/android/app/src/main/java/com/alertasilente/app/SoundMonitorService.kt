package com.alertasilente.app

import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioRecord
import android.os.Build
import android.os.IBinder
import android.os.SystemClock
import androidx.core.app.NotificationCompat
import kotlinx.coroutines.*
import org.tensorflow.lite.task.audio.classifier.AudioClassifier

/** Servicio en primer plano: micrófono -> YAMNet (TFLite) -> AlertEngine (Kotlin puro) -> alertas. */
class SoundMonitorService : Service() {
    private val scope = CoroutineScope(Dispatchers.Default + SupervisorJob())
    private var job: Job? = null
    private var record: AudioRecord? = null
    private var classifier: AudioClassifier? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == "STOP") {
            stopSelf()
            return START_NOT_STICKY
        }
        if (job?.isActive == true) return START_STICKY
        val store = SettingsStore(this)
        val notifier = AlertNotifier(this, store)
        val foreground = NotificationCompat.Builder(this, AlertNotifier.CHANNEL_SERVICE)
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentTitle("AlertaSilente AI: micrófono activo")      // el estado del micrófono siempre es visible
            .setContentText("Detectando sonidos importantes. Ábrela para detener.")
            .addAction(android.R.drawable.ic_media_pause, "Detener", android.app.PendingIntent.getService(this, 2,
                Intent(this, SoundMonitorService::class.java).setAction("STOP"),
                android.app.PendingIntent.FLAG_IMMUTABLE or android.app.PendingIntent.FLAG_UPDATE_CURRENT))
            .setOngoing(true).build()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q)
            startForeground(1, foreground, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
        else startForeground(1, foreground)

        job = scope.launch {
            try {
                val c = AudioClassifier.createFromFile(this@SoundMonitorService, MODEL_FILE)
                val tensor = c.createInputTensorAudio()
                val rec = c.createAudioRecord().also { it.startRecording() }
                classifier = c; record = rec
                AlertBus.setError(null); AlertBus.setListening(true)
                val engine = AlertEngine(store.engineSettings())
                while (isActive) {
                    engine.settings = store.engineSettings()            // los cambios de la pantalla se aplican en vivo
                    tensor.load(rec)
                    val scores = HashMap<String, Double>()
                    for (cat in c.classify(tensor)[0].categories) {
                        val s = cat.score.toDouble()
                        if (s > (scores[cat.label] ?: 0.0)) scores[cat.label] = s
                    }
                    val now = SystemClock.elapsedRealtime() / 1000.0     // reloj monótono, no cambia con la hora del sistema
                    engine.process(scores, now).forEach { notifier.notify(it) }
                    delay(500)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: SecurityException) {
                AlertBus.setError("Falta el permiso de micrófono. Concédelo en Ajustes.")
            } catch (e: Exception) {
                AlertBus.setError("No se pudo escuchar: ${e.message}")
            } finally {
                AlertBus.setListening(false)
                stopSelf()
            }
        }
        return START_STICKY
    }

    override fun onDestroy() {
        job?.cancel()
        record?.stop(); record?.release()
        classifier?.close()
        scope.cancel()
        AlertBus.setListening(false)
        super.onDestroy()
    }

    companion object { const val MODEL_FILE = "yamnet.tflite" }
}
