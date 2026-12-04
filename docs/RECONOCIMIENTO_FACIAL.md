# Inicio de sesión con reconocimiento facial

Se puede **registrar el rostro** de una cuenta (después de crearla, con la sesión iniciada) y luego **entrar con la cara** en lugar de escribir o dictar la contraseña.
Está disponible en el escritorio (cámara de la PC) y en el celular / app Android (cámara frontal).

## Cómo se usa
1. Inicia sesión con usuario y contraseña. Ve a **Cuenta → Registrar mi rostro**.
2. Mira a la cámara y **gira la cabeza despacio a un lado y al otro** (es la prueba de que hay una persona y no una foto fija). Se toman varias muestras.
3. La próxima vez, en la pantalla de acceso pulsa **Entrar con el rostro**. Si falla, siempre puedes usar usuario y contraseña.
4. Para olvidar tu rostro: **Cuenta → Quitar rostro**. El administrador también puede quitarlo.

## Cómo funciona (y qué se guarda)
| Paso | Escritorio | Celular / app Android |
|---|---|---|
| Detección del rostro | YuNet (OpenCV) | YuNet (ONNX Runtime Web, WebAssembly) |
| Vector del rostro (128 números) | SFace int8 (OpenCV) | SFace int8 (ONNX Runtime Web) |
| Comparación | Similitud coseno ≥ 0,45 con margen de 0,05 sobre el segundo mejor | Igual (el teléfono calcula; la PC o el almacén local valida) |
| Prueba de vida | Rango de giro de cabeza ≥ 0,22 entre las muestras y todas deben ser de la misma persona (≥ 0,55) | Igual |

* **No se guarda ninguna foto ni video**: solo hasta 5 vectores de 128 números por cuenta. Con ellos no se puede reconstruir tu cara de forma práctica, pero sí identificarte; trátalos como un dato personal.
* Los modelos (`models/face`, ~10 MB) vienen incluidos y todo se procesa **en el propio dispositivo**; no se envía nada a internet.
* Defensas: tras 5 intentos fallidos seguidos de rostro se bloquea el acceso facial (30 s, creciendo hasta 15 min); las cuentas con contraseña temporal no pueden entrar con el rostro; por defecto **los administradores no pueden entrar con el rostro** (el administrador puede activarlo en Políticas).

## Límites que debes conocer (honestidad)
* **Umbral sin calibrar.** El umbral 0,45 sale de la referencia del modelo SFace, no de una medición propia: solo se dispuso de **2 identidades reales** de prueba, así que **no se midieron tasas de falsa aceptación/rechazo**. Antes de confiar en él, hay que probarlo con muchas personas.
* **No es a prueba de engaños.** La prueba de giro rechaza una foto fija o una foto movida, pero **un video de la persona o una máscara 3D podrían engañarla**. Por eso el rostro es una comodidad opcional, no un sustituto de la contraseña para datos críticos.
* **En el celular conectado a la PC, el vector y el giro de cabeza los calcula el celular y la PC los acepta.** Alguien con conocimientos, conectado a tu red local y con una foto tuya, podría fabricar esos datos sin pasar por la cámara y saltarse la prueba de giro. Contra eso solo protegen el bloqueo por intentos, la contraseña de los administradores (el rostro de administrador está apagado de fábrica) y no exponer la PC fuera de tu red. En la PC y en la app Android independiente, el cálculo ocurre en el mismo equipo que decide.
* La luz muy baja, contraluz, gorras o mascarilla bajan la fiabilidad.
* Gemelos o familiares muy parecidos pueden confundirse.
* En el teléfono la velocidad no se midió en un equipo real (en el entorno de prueba, 0,65–0,9 s por cuadro en CPU).
* La cámara y el micrófono del teléfono **no se probaron en un teléfono físico**: en las pruebas se usó Chromium con cámara simulada.

## Cómo se verificó
* Los vectores calculados en JavaScript (ONNX Runtime Web) y en Python (OpenCV) coinciden con similitud ≈ 0,99 sobre las mismas imágenes.
* Pruebas automáticas: registro, entrada, rechazo de otra persona, rechazo de foto, bloqueo por intentos, cuentas temporales, políticas, y el flujo completo en Chromium con cámara de video simulada (`tests/test_e2e_accounts.py`, `tests/test_a13_face.py`).
* La prueba de giro de cabeza en el navegador se probó con el ángulo fijado por la prueba, no con una cabeza real girando.

## Evidencia de esta entrega
Las capturas se obtuvieron en Microsoft Edge con los modelos YuNet y SFace incluidos y video de prueba. El marco sigue la caja devuelta por YuNet. El verde y el texto indican detección facial; el giro y la identidad se evalúan después.

| Registro | Ingreso |
|---|---|
| ![Rostro detectado durante el registro](img/capturas/rostro_registro_encuadre.png) | ![Rostro detectado durante el ingreso](img/capturas/rostro_ingreso_encuadre.png) |
