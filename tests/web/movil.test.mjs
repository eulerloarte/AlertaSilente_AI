import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { patchManifest, PERMISSIONS } from '../../frontend/movil/scripts/patch-android.mjs';

const BASE = `<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <application
        android:allowBackup="true"
        android:icon="@mipmap/ic_launcher">
    </application>
    <uses-permission android:name="android.permission.INTERNET" />
</manifest>`;

test('el manifiesto recibe cámara, micrófono y vibración sin duplicar nada', () => {
  const once = patchManifest(BASE), twice = patchManifest(once);
  assert.equal(once, twice);
  for (const p of PERMISSIONS) assert.equal(once.split(`"${p}"`).length - 1, 1, p);
  assert.ok(once.includes('android.permission.CAMERA') && once.includes('android.permission.RECORD_AUDIO'));
  assert.ok(once.includes('android:allowBackup="false"') && !once.includes('allowBackup="true"'));
  assert.ok(once.includes('android:usesCleartextTraffic="false"'));
  assert.ok(once.includes('android:name="android.hardware.camera" android:required="false"'));
});

test('la configuración de Capacitor apunta a www y usa https', () => {
  const cfg = JSON.parse(readFileSync(new URL('../../frontend/movil/capacitor.config.json', import.meta.url), 'utf8'));
  assert.equal(cfg.webDir, 'www');
  assert.equal(cfg.server.androidScheme, 'https');
  assert.match(cfg.appId, /^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$/);
});
