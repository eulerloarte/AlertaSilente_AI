package com.alertasilente.app;

import android.Manifest;
import android.content.Intent;
import android.os.Build;
import androidx.core.content.ContextCompat;
import com.getcapacitor.*;
import com.getcapacitor.annotation.*;

@CapacitorPlugin(name="MonitorAmbiental", permissions={
    @Permission(alias="mic",strings={Manifest.permission.RECORD_AUDIO}),
    @Permission(alias="alerts",strings={Manifest.permission.POST_NOTIFICATIONS})
})
public class MonitorPlugin extends Plugin {
    @PluginMethod public void start(PluginCall call) {
        if(getPermissionState("mic")!=PermissionState.GRANTED){
            requestPermissionForAlias("mic",call,"afterMic");return;
        }
        afterMic(call);
    }
    @PermissionCallback private void afterMic(PluginCall call){
        if(getPermissionState("mic")!=PermissionState.GRANTED){call.reject("Micrófono bloqueado. Revisa los permisos de la aplicación.");return;}
        if(Build.VERSION.SDK_INT>=33 && getPermissionState("alerts")!=PermissionState.GRANTED){
            requestPermissionForAlias("alerts",call,"afterAlerts");return;
        }
        afterAlerts(call);
    }
    @PermissionCallback private void afterAlerts(PluginCall call){
        if(Build.VERSION.SDK_INT>=33 && getPermissionState("alerts")!=PermissionState.GRANTED){call.reject("Activa las notificaciones para recibir avisos con la pantalla bloqueada.");return;}
        try {
            SettingsStore settings=new SettingsStore(getContext());
            settings.setSensitivity(call.getDouble("sensitivity",0.5));
            settings.setVibrationEnabled(call.getBoolean("vibration",true));
            settings.setFlashEnabled(false);
            getContext().getSharedPreferences("alertasilente",0).edit().putString("webSettings",call.getData().toString()).apply();
            ContextCompat.startForegroundService(getContext(),new Intent(getContext(),SoundMonitorService.class));
            call.resolve();
        }catch(RuntimeException e){call.reject("No se pudo activar el servicio de escucha.",e);}
    }
    @PluginMethod public void stop(PluginCall call){
        getContext().stopService(new Intent(getContext(),SoundMonitorService.class));call.resolve();
    }
    @PluginMethod public void status(PluginCall call){
        JSObject result=new JSObject();
        result.put("active",AlertBus.INSTANCE.getListening().getValue());
        result.put("error",AlertBus.INSTANCE.getError().getValue());
        AlertBus.Shown last=AlertBus.INSTANCE.getLast().getValue();
        if(last!=null){
            JSObject event=new JSObject();
            event.put("title",last.getTitle());event.put("message",last.getMessage());
            event.put("timestamp",last.getTimeMs());event.put("confidence",last.getConfidence()/100.0);
            result.put("last",event);
        }
        call.resolve(result);
    }
}
