# Cómo ejecutar y probar la edición 3

## 1. Instalar (una vez)

**Windows:** doble clic en `herramientas/INSTALAR_Y_EJECUTAR.bat` (necesita internet la primera vez).
**Linux/macOS:** `bash herramientas/instalar_y_ejecutar.sh`.

Manual:
```bash
python -m venv backend/.venv
backend\.venv\Scripts\activate            # Linux/macOS: source backend/.venv/bin/activate
pip install -r requirements.txt
python backend/main.py doctor             # dice qué funciona y qué falta
python backend/main.py doctor --mic       # además graba 2 s (en memoria) para probar el micrófono de verdad
python scripts/precache_models.py # opcional: Whisper para los subtítulos de la PC
```

## 2. Abrir la aplicación

| Qué | Cómo |
|---|---|
| Ventana de escritorio (misma interfaz que el teléfono) | `herramientas/INICIAR.bat` · `herramientas/iniciar.sh` · `python backend/main.py gui` |
| Sin micrófono (alertas simuladas) | `python backend/main.py gui --simulate` · `python backend/main.py gui --simulate` |
| Pantallas Qt anteriores (respaldo) | `python backend/main.py gui --clasica` |
| Solo el servidor para teléfonos | `herramientas/INICIAR_CELULAR.bat` · `python backend/main.py web --lan` |

La primera vez la ventana pide **crear la cuenta del administrador**. Después aparece la bienvenida: elige dónde la usarás y prueba un aviso.

## 3. Conectar un teléfono (sin escribir IPs)

1. PC y teléfono en la **misma red Wi-Fi**.
2. En la PC: **Dispositivos → Permitir que los teléfonos se conecten**. Aparece un QR.
3. En el teléfono: escanear el QR con la cámara. La primera vez el navegador avisa del certificado: **Avanzado → Continuar** (es el de tu PC).
4. Crear o usar una cuenta. Para instalarla como app: menú del navegador → *Instalar aplicación*.

Si Windows pregunta por el firewall, permite el acceso en **redes privadas**.

### Desde otra red (datos móviles u otro Wi-Fi)

1. La PC necesita internet. En **Dispositivos → Conectar desde otras redes**, activa **Enlace seguro por internet**.
   La primera vez descarga `cloudflared` (unos 40 MB, solo una vez) y en segundos muestra un QR.
2. El teléfono escanea el QR y entra con su cuenta. No aparece aviso de certificado.
3. El enlace cambia cada vez que lo activas y se apaga al desactivarlo o cerrar AlertaSilente. Por este camino los
   avisos llegan cada 2-3 segundos.

**Alternativa en tiempo real:** instala Tailscale (gratis) en la PC y en los teléfonos con la misma cuenta. La PC
mostrará su dirección 100.x con su propio QR.

## 4. Recorrido de prueba (dos personas)

| Paso | Persona A (PC) | Persona B (teléfono) | Qué debe pasar |
|---|---|---|---|
| 1 | Inicio → **Escuchar** | | «Lo que oigo ahora» muestra barras; el chip dice «Escuchando (PC)» |
| 2 | Hacer sonar un timbre o una alarma cerca | | Aviso a pantalla completa en la PC **y** vibración y aviso en el teléfono |
| 3 | Salas → **Crear sala rápida** | | Aparece un código de 4 números y un QR |
| 4 | | Salas → **Unirme con código** → escribir los 4 números | B entra; en la PC su avatar aparece con el punto verde |
| 5 | | **Quiero hablar** | En la PC suena un aviso, se lee «Atención, B quiere hablar» y aparece la franja amarilla |
| 6 | **Ceder la palabra** | | B ve la franja azul «Tienes la palabra» |
| 7 | Escribir y pulsar **Decirlo en voz alta** | | El texto aparece en el chat marcado «leído en voz alta» y se oye |
| 8 | Turnos → **Atiendo un lugar** → Abrir ahora | Turnos → **Espero mi turno** → código → **Dame un número** | B recibe A-01 (tarjeta azul) |
| 9 | **Llamar al siguiente** | | La tarjeta de B se vuelve amarilla, vibra y muestra «Ventanilla 1»; B toca **Ya voy** (verde) |
| 10 | Ajustes → perfil **De noche** | | En «Probar alertas» solo quedan los sonidos urgentes |

## 5. Pruebas automáticas

```bash
pip install -r requirements-dev.txt
python -m playwright install chromium      # para las pruebas con navegador
python -m pytest -q                        # 463 pruebas: motor, base de datos, salas, servidor, navegador real
node --test tests/web/*.test.mjs           # motor JS y ajustes (igual que Python y Kotlin)
```

Las pruebas con navegador (`test_e2e_*.py`) abren Chromium sin pantalla con dos personas a la vez; se omiten solas si Chromium no está instalado.
La paridad con Kotlin (`test_kotlin_engine_matches_python`) se ejecuta si `kotlinc` está en el PATH.

## 6. Evaluación de la detección

```bash
python scripts/download_esc50.py
python scripts/run_evaluation.py --esc50 RUTA_ESC50 --out docs/evaluacion
python scripts/build_eval_doc.py           # regenera docs/EVALUACION.md
```

## 7. APK de Android

`movil/construir_apk.bat` (Windows, con Android Studio y Node instalados) o el flujo de GitHub Actions `.github/workflows/android-apk.yml`.
El APK empaqueta la misma carpeta `web/`.

Si solo cambió `web/` (sin Android Studio):

```bash
python scripts/reempaquetar_apk.py --base movil/AlertaSilente-base.apk --out movil/AlertaSilente.apk --version-code 6
```

`entregables/AlertaSilente-edicion5.apk` se generó así. **Antes de instalarlo, desinstala la versión anterior** (está firmada con
otra clave). Las cuentas guardadas solo en el teléfono se pierden: créalas de nuevo.

## 8. Problemas frecuentes

| Problema | Solución |
|---|---|
| La ventana se abre en el navegador en vez de una ventana propia | Falta QtWebEngine: `pip install --upgrade PySide6` |
| «La PC está en modo simulación» | No se encontró micrófono o se abrió con `--simulate` |
| El teléfono no abre la dirección del QR | Misma Wi-Fi; permitir Python en el firewall (red privada) |
| La cámara o el micrófono no funcionan en el teléfono | Hay que aceptar el certificado (paso 3.3); el navegador solo los permite en conexión segura |
| Copiaste el proyecto de otra PC y el micrófono o el QR fallan | No copies la carpeta `data/` (cuentas, certificado y registros de la otra PC). Si ya la copiaste, `doctor` lo avisa y el certificado se regenera solo al activar los teléfonos |
| `doctor` dice «IP para los teléfonos: adaptador virtual» | Desactiva la VPN o WSL/Hyper-V mientras presentas, o usa una de las direcciones alternativas que aparecen bajo el QR |
| No puedo entrar con el rostro siendo administrador | Por seguridad los administradores entran con contraseña. Al registrar el rostro marca «Permitir que los administradores entren con el rostro», o actívalo en Administración |
| Los subtítulos de la PC no arrancan | `python scripts/precache_models.py` y el grupo de subtítulos instalado (`python backend/main.py doctor`) |
