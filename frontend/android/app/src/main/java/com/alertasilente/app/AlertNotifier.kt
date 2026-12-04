package com.alertasilente.app

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.hardware.camera2.CameraManager
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import androidx.core.app.NotificationCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Salidas multisensoriales: notificación visible en pantalla bloqueada + vibración + destello de linterna. */
class AlertNotifier(private val ctx: Context, private val settings: SettingsStore) {
    private val nm = ctx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
    private val camera = ctx.getSystemService(Context.CAMERA_SERVICE) as CameraManager
    private val scope = CoroutineScope(Dispatchers.Default)
    private var nextId = 1000

    init {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            nm.createNotificationChannel(NotificationChannel(
                CHANNEL_ALERTS, "Alertas de sonido", NotificationManager.IMPORTANCE_HIGH).apply {
                lockscreenVisibility = android.app.Notification.VISIBILITY_PUBLIC
                enableVibration(false)          // la vibración la controla la app (patrón por prioridad)
            })
            nm.createNotificationChannel(NotificationChannel(
                CHANNEL_SERVICE, "Monitoreo activo", NotificationManager.IMPORTANCE_LOW))
        }
    }

    @Suppress("DEPRECATION")
    private val vibrator: Vibrator =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S)
            (ctx.getSystemService(Context.VIBRATOR_MANAGER_SERVICE) as VibratorManager).defaultVibrator
        else ctx.getSystemService(Context.VIBRATOR_SERVICE) as Vibrator

    fun notify(alert: DetectedAlert) {
        if(settings.historyOnly(alert.rule.key)){ AlertBus.publish(alert); return }
        val repeats = if (alert.repeats > 1) " (x${alert.repeats})" else ""
        val n = NotificationCompat.Builder(ctx, CHANNEL_ALERTS)
            .setSmallIcon(android.R.drawable.ic_dialog_alert)
            .setContentTitle("${alert.rule.title}$repeats - ${(alert.confidence * 100).toInt()} %")
            .setContentText(alert.rule.message)
            .setSubText("Prioridad: ${alert.priority.label}")      // la prioridad también va escrita, no solo en el color
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_ALARM)
            .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
            .setAutoCancel(true)
            .build()
        nm.notify(nextId++, n)
        if (settings.vibrationEnabled && vibrator.hasVibrator())
            vibrator.vibrate(VibrationEffect.createWaveform(alert.priority.vibration, -1))
        if (settings.flashEnabled) flashTorch(if (alert.priority.level >= Priority.HIGH.level) 6 else 3)
        AlertBus.publish(alert)
    }

    /** Destello lento (2 por segundo como máximo) para no resultar molesto ni peligroso (fotosensibilidad). */
    private fun flashTorch(times: Int) = scope.launch {
        try {
            val id = camera.cameraIdList.firstOrNull() ?: return@launch
            repeat(times) {
                camera.setTorchMode(id, true); delay(250)
                camera.setTorchMode(id, false); delay(250)
            }
        } catch (_: Exception) { /* sin linterna disponible */ }
    }

    companion object {
        const val CHANNEL_ALERTS = "alerts"
        const val CHANNEL_SERVICE = "service"
    }
}
