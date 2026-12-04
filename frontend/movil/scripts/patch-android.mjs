// Ajusta el AndroidManifest.xml que genera Capacitor: permisos de cámara y micrófono (el rostro y el sonido se
// procesan en el teléfono), vibración y avisos; sin copias de seguridad automáticas (la base de datos de cuentas
// y las huellas faciales no deben salir del teléfono) y sin tráfico sin cifrar.
import { existsSync, readFileSync, writeFileSync, mkdirSync, copyFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const PERMISSIONS = [
  'android.permission.INTERNET', 'android.permission.FOREGROUND_SERVICE', 'android.permission.FOREGROUND_SERVICE_MICROPHONE',
  'android.permission.CAMERA',
  'android.permission.RECORD_AUDIO',
  'android.permission.MODIFY_AUDIO_SETTINGS',
  'android.permission.VIBRATE',
  'android.permission.POST_NOTIFICATIONS',
];
export const FEATURES = [
  ['android.hardware.camera', 'false'],
  ['android.hardware.camera.front', 'false'],
  ['android.hardware.microphone', 'false'],
];

/** Devuelve el manifiesto ajustado. Se puede aplicar varias veces: no duplica nada. */
export function patchManifest(xml) {
  let out = xml;
  const add = line => { if (!out.includes(line.trim())) out = out.replace('</manifest>', `${line}\n</manifest>`); };
  for (const p of PERMISSIONS) add(`    <uses-permission android:name="${p}" />`);
  for (const [name, required] of FEATURES) add(`    <uses-feature android:name="${name}" android:required="${required}" />`);
  const setAttr = (name, value) => {
    const re = new RegExp(`android:${name}="[^"]*"`);
    out = re.test(out) ? out.replace(re, `android:${name}="${value}"`) : out.replace('<application', `<application\n        android:${name}="${value}"`);
  };
  setAttr('allowBackup', 'false');
  setAttr('usesCleartextTraffic', 'false');
  if (!out.includes('android:name=".SoundMonitorService"')) out=out.replace('</application>', '<service android:name=".SoundMonitorService" android:exported="false" android:foregroundServiceType="microphone" /></application>');
  return out;
}

const here = dirname(fileURLToPath(import.meta.url));
const manifest = join(here, '..', 'android', 'app', 'src', 'main', 'AndroidManifest.xml');
if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  if (!existsSync(manifest)) {
    console.error('Todavía no existe movil/android. Ejecuta primero: npm run android:agregar');
    process.exit(1);
  }
  writeFileSync(manifest, patchManifest(readFileSync(manifest, 'utf8')));
  const app=join(here,'../android/app'), java=join(app,'src/main/java/com/alertasilente/app');
  mkdirSync(java,{recursive:true});
  const original=join(here,'../../android/app/src/main');
  for(const name of ['AlertBus','AlertLogic','AlertNotifier','SettingsStore','SoundMonitorService'])
    copyFileSync(join(original,'java/com/alertasilente/app',name+'.kt'),join(java,name+'.kt'));
  copyFileSync(join(original,'assets/yamnet.tflite'),join(app,'src/main/assets/yamnet.tflite'));
  copyFileSync(join(here,'../native/MonitorPlugin.java'),join(java,'MonitorPlugin.java'));
  const main=join(java,'MainActivity.java');
  let source=readFileSync(main,'utf8');
  if(!source.includes('registerPlugin(MonitorPlugin.class)')) {
    source=source.replace(/extends BridgeActivity\s*\{/, 'extends BridgeActivity {\n    @Override public void onCreate(android.os.Bundle state) { registerPlugin(MonitorPlugin.class); super.onCreate(state); }');
    writeFileSync(main,source);
  }
  const rootBuild=join(app,'../build.gradle'),appBuild=join(app,'build.gradle');
  let rootText=readFileSync(rootBuild,'utf8'),appText=readFileSync(appBuild,'utf8');
  if(!rootText.includes('kotlin-gradle-plugin')) writeFileSync(rootBuild, rootText.replace(/dependencies\s*\{/, 'dependencies {\n        classpath "org.jetbrains.kotlin:kotlin-gradle-plugin:2.2.21"'));
  if(!appText.includes('tensorflow-lite-task-audio')) writeFileSync(appBuild, appText+`
apply plugin: 'org.jetbrains.kotlin.android'
kotlin { jvmToolchain(21) }
android { androidResources { noCompress += 'tflite' } }
dependencies {
    implementation 'org.tensorflow:tensorflow-lite-task-audio:0.4.4'
    implementation 'org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.1'
}
`);
  console.log('AndroidManifest.xml ajustado (permisos de cámara y micrófono, sin copias de seguridad).');
}
