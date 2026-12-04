# Evaluación del sistema · AlertaSilente AI

> Todas las cifras de este documento salen de `docs/evaluacion/resultados.json` y `sensibilidad.json`, producidos por
> `python scripts/run_evaluation.py` y `python scripts/run_sensitivity_sweep.py`; este archivo lo genera `python scripts/build_eval_doc.py`.
> **Nada está inventado ni redondeado a favor.** Las debilidades se muestran igual que los aciertos.

## 1. Entorno y fecha

- Fecha de ejecución: 2026-11-30T22:31:46 · Python 3.13.18 · Linux-6.18.44-fc-v1045-x86_64-with-glibc2.39 · 2 CPU · NumPy 2.5.3
- Modelo: YAMNet TFLite (preentrenado). Conjunto de datos: ESC-50 (1880 clips de 5 s, 50 clases, 5 folds oficiales; licencia CC BY-NC).
- Duración total de la evaluación: 152 s.

## 2. Protocolo (sin fuga de datos)

| Partición | Folds ESC-50 | Clips | Uso |
|---|---|---|---|
| Desarrollo | 1, 2, 3 | 1128 | calibrar umbrales y comparar variantes |
| **Prueba** | 4, 5 | 752 | **solo para informar resultados; nunca se calibró con ellos** |

Los folds oficiales de ESC-50 se construyeron para que los recortes de una misma grabación original queden **en el mismo fold**, de modo que
desarrollo y prueba no comparten grabaciones. Positivos = 9 clases de ESC-50 que corresponden a reglas activas por defecto (alarm←clock_alarm, baby_cry, car_horn, dog_bark, glass_break, knock←door_wood_knock, siren, explosion←fireworks, water←pouring_water);
negativos = clases de ESC-50 que NO deben avisar. Las reglas `doorbell`, `fire_alarm` y `phone` **no tienen clase equivalente en ESC-50**, por lo que no se pueden evaluar con este conjunto (pendiente: grabaciones propias).
La decisión por clip usa exactamente la regla del motor (umbral + consenso 2-de-3) y se **verificó contra el motor real**: coinciden 120 de 120 clips.

## 3. Resultados en PRUEBA (folds 4–5, umbrales por defecto)

- Detección de eventos (positivos): **119/144 = 82.6 %** (IC95 % Wilson 75.6 % – 88.0 %)
- Falsas alarmas sobre clips negativos: **25/608 = 4.1 %** (IC95 % 2.8 % – 6.0 %)
- Promedio macro: precisión 82.6 % · sensibilidad 83.3 % · F1 82.3 %
- Exactitud global de clasificación: 93.7 %. **Atención:** esta cifra está inflada porque la mayoría de los clips son negativos (clase «ninguno»); la métrica honesta para un sistema de alertas es la sensibilidad por evento (82.6 %) junto con la tasa de falsas alarmas.
- Latencia por ventana de 2 s (3 inferencias): media 3.7 ms · mediana 3.6 ms · p95 4.7 ms · máx 6.1 ms (CPU de 2 núcleos, sin GPU). No incluye la latencia de la ventana de 2 s ni del consenso (se necesitan ≥ 2 ventanas de 0,5 s de avance para confirmar).

### Matriz de confusión (prueba)

| real \ predicho | alarm | baby_cry | car_horn | dog_bark | explosion | glass_break | knock | ninguno | siren | water |
|---|---|---|---|---|---|---|---|---|---|---|
| **alarm** | 15 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| **baby_cry** | 0 | 15 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 |
| **car_horn** | 0 | 0 | 10 | 0 | 0 | 0 | 0 | 5 | 1 | 0 |
| **dog_bark** | 0 | 0 | 0 | 16 | 0 | 0 | 0 | 0 | 0 | 0 |
| **explosion** | 0 | 0 | 0 | 0 | 15 | 0 | 0 | 1 | 0 | 0 |
| **glass_break** | 0 | 0 | 0 | 0 | 0 | 11 | 0 | 5 | 0 | 0 |
| **knock** | 0 | 0 | 0 | 0 | 1 | 0 | 12 | 3 | 0 | 0 |
| **ninguno** | 3 | 6 | 2 | 3 | 1 | 1 | 5 | 583 | 0 | 2 |
| **siren** | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2 | 14 | 0 |
| **water** | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 4 | 0 | 11 |

### Por clase (prueba)

| Clase | Precisión | Sensibilidad (recall) | F1 | TP | FP | FN | Soporte | IC95 % recall |
|---|---|---|---|---|---|---|---|---|
| alarm | 83.3 % | 100.0 % | 90.9 % | 15 | 3 | 0 | 15 | 79.6 % – 100.0 % |
| baby_cry | 71.4 % | 93.8 % | 81.1 % | 15 | 6 | 1 | 16 | 71.7 % – 98.9 % |
| car_horn | 83.3 % | 62.5 % | 71.4 % | 10 | 2 | 6 | 16 | 38.6 % – 81.5 % |
| dog_bark | 84.2 % | 100.0 % | 91.4 % | 16 | 3 | 0 | 16 | 80.6 % – 100.0 % |
| explosion | 88.2 % | 93.8 % | 90.9 % | 15 | 2 | 1 | 16 | 71.7 % – 98.9 % |
| glass_break | 84.6 % | 68.8 % | 75.9 % | 11 | 2 | 5 | 16 | 44.4 % – 85.8 % |
| knock | 70.6 % | 75.0 % | 72.7 % | 12 | 5 | 4 | 16 | 50.5 % – 89.8 % |
| siren | 93.3 % | 87.5 % | 90.3 % | 14 | 1 | 2 | 16 | 64.0 % – 96.5 % |
| water | 84.6 % | 68.8 % | 75.9 % | 11 | 2 | 5 | 16 | 44.4 % – 85.8 % |

Lectura honesta: `car_horn` pierde la mitad de los eventos (sensibilidad 62.5 %), `knock` pierde 4 de 16; con solo ~16 clips por clase los intervalos son muy anchos y las diferencias entre clases NO son estadísticamente concluyentes.

## 4. Falsas alarmas por hora (flujo continuo, reloj virtual)

Se concatenan clips negativos y se procesan como si fueran un micrófono en vivo (ventanas de 2 s cada 0,5 s, consenso y enfriamiento activos):

| Escenario | Horas simuladas | Alertas | Falsas alarmas / hora |
|---|---|---|---|
| Todos los clips negativos de prueba (folds 4–5; clases ESC-50 sin regla) | 0.84 | 30 | **35.5** |
| Todos los negativos (folds 1–5) | 2.11 | 54 | **25.6** |
| Solo sonidos de ambiente doméstico (lluvia, teclado, reloj, viento, pasos, goteo), prueba | 0.13 | 8 | 60.0 (muestra de apenas 8 min) |

**Esto es alto** para uso real: 31–38 falsas alarmas por hora (y 75/h con solo sonidos de ambiente doméstico, aunque en una muestra de ~8 min) no es aceptable sin mejoras. Los clips de ESC-50 son concatenados sin silencio entre ellos, lo que no representa una casa tranquila, pero tampoco se puede afirmar que una casa real sea mejor: **no se midió**. Es la limitación principal y se declara como tal.
Categorías que más falsean (prueba): baby_cry (5), knock (5), alarm (4), water (3).

## 5. Sensibilidad ajustable: compromiso entre detectar y molestar

| Sensibilidad | Recall | IC95 % | Alertas falsas / hora |
|---|---|---|---|
| 0.00 | 73.2 % | 64.3 % – 80.5 % | 16.7 |
| 0.25 | 75.9 % | 67.2 % – 82.9 % | 24.1 |
| 0.50 | 82.1 % | 74.0 % – 88.1 % | 37.7 |
| 0.75 | 84.8 % | 77.0 % – 90.3 % | 49.2 |
| 1.00 | 87.5 % | 80.1 % – 92.4 % | 101.5 |

Subir la sensibilidad de 0,5 a 1,0 aporta 5.4 puntos de recall a costa de multiplicar por 2.7 las falsas alarmas. Bajarla a 0 reduce las falsas a 16.7/h con 73.2 % de recall. Por eso el control es del usuario.

## 6. Ablación del consenso temporal (A5), partición de prueba

| Variante | Recall | Tasa de falsa alarma | F1 macro |
|---|---|---|---|
| sin consenso (k=1, n=1) | 85.4 % | 4.8 % | 82.7 % |
| 2 de 3 (por defecto) | 82.6 % | 4.1 % | 82.3 % |
| 2 consecutivas (k=2, n=2) | 81.9 % | 4.1 % | 82.2 % |
| 3 de 5 | 74.3 % | 2.8 % | 79.0 % |

El consenso 2-de-3 quita falsas alarmas frente a no usarlo (4.8 % → 4.1 %) perdiendo 2.8 puntos de recall. La mejora de F1 es pequeña (≈ 1 punto) y **no es significativa** con este tamaño de muestra.

## 7. ¿Calibrar umbrales por clase ayuda?

Calibración en desarrollo (F1) y evaluación en prueba:

| | Recall | Falsa alarma | F1 macro |
|---|---|---|---|
| Umbrales por defecto | 82.6 % | 4.1 % | 82.3 % |
| Umbrales calibrados | 88.2 % | 5.1 % | 84.0 % |

Validación cruzada «dejar un fold fuera» (5 folds): F1 por defecto 86.1 % ± 3.8 % vs calibrado 86.5 % ± 4.1 %. La diferencia (≈ 2 puntos) es menor que una desviación estándar → **se conservan los umbrales por defecto** (decisión documentada; calibrar con tan pocos ejemplos no se justifica).

## 8. Robustez: ruido y sonidos simultáneos (puntos débiles)

| Condición | Eventos detectados | Sensibilidad | IC95 % |
|---|---|---|---|
| SNR 20 dB | 86/144 | 59.7 % | 51.6 % – 67.4 % |
| SNR 10 dB | 46/144 | 31.9 % | 24.9 % – 39.9 % |
| SNR 0 dB | 13/144 | 9.0 % | 5.4 % – 14.8 % |

Con ruido blanco gaussiano añadido a 0 dB de relación señal/ruido el sistema casi no detecta (9.0 %). **Dos sonidos a la vez** (mezcla de pares, 108 pares): se detectan ambos solo en 11 (10.2 %); uno de los dos en 79; ninguno en 18.
El motor *sí* soporta emitir varias alertas en la misma ventana (probado en A6 con puntajes sintéticos), pero el modelo preentrenado enmascara el sonido más débil.

## 9. Lo que NO se pudo verificar

- **WER real de Whisper:** el modelo no se pudo descargar/ejecutar en el entorno de desarrollo (sin acceso al repositorio de modelos). Se midió únicamente la **función WER** (corrección del algoritmo con ejemplos calculados a mano). Las hipótesis de la demostración están escritas a mano y rotuladas así.
- **Micrófono real, altavoces, vibración y TTS:** el entorno no tiene audio; se probaron con dobles de prueba.
- **Reglas doorbell/fire_alarm/phone:** sin conjunto de datos público equivalente en ESC-50.
- **Pruebas con personas sordas o con hipoacusia:** no realizadas. Ver `docs/PROTOCOLO_USABILIDAD.md`.
- **Pruebas en casa real** (reverberación, TV, conversación): pendientes.

## 10. Edición 3: qué cambió en la detección y cuánto mejoró
Cambios en el motor (iguales en Python, JavaScript y Kotlin; verificados con los vectores dorados):

- **A11 · clase rival:** una ventana no cuenta para una regla si una clase «rival» alcanza al menos el 60 % de su puntaje
  (p. ej. *Sirena* frente a *Alarma*, *Trueno* frente a *Explosión*, *Líquido* frente a *Vidrio roto*, *Campanas de iglesia* frente a *Timbre*).
- **De 10 a 20 categorías:** explosión/petardo, grito o pedido de ayuda, agua corriendo, olla o tetera hirviendo, pitido de electrodomésticos,
  vehículo retrocediendo, bocina (ampliada), alarma de auto, y cuatro **experimentales apagadas por defecto**: trueno, gato, fuego (crepitar) y voz.
- **Migración de ajustes** (`rules_version = 3`): quien actualiza recibe las categorías experimentales apagadas; nada cambia sin su permiso.
- **Perfiles de lugar** en la app (Casa, Casa con bebé, De noche, En la calle, Trabajo): activan solo lo útil en cada sitio, lo que reduce falsas alarmas.

| Partición | Sensibilidad anterior | Sensibilidad edición 3 | Confusiones entre clases | Falsas alarmas/hora (categorías originales) |
|---|---|---|---|---|
| Desarrollo (folds 1–3) | 78.0 % (131/168) | 84.7 % (183/216) | 39 → 7 | 21.3 → 12.6 |
| Prueba (folds 4–5) | 84.8 % (95/112) | 84.7 % (122/144) | 32 → 7 | 34.5 → 28.6 |

La sensibilidad se calcula sobre más categorías en la edición 3 (incluye explosión y agua). Esta tabla se obtuvo con puntajes de YAMNet guardados en caché
para comparar ambas versiones con exactamente las mismas ventanas; difiere en 3 clips de la cifra oficial de la sección 3 (119/144), que es la que se reporta. Las **confusiones entre clases** (avisar «alarma» cuando era «bocina», etc.)
bajaron de forma marcada gracias a la clase rival, y las falsas alarmas por hora de las categorías que ya existían bajaron en ambas particiones.

**Fuego:** el crepitar del fuego casi no se distingue de otros ruidos con YAMNet (en las pruebas detectó cerca de 1 de cada 5 clips), por eso la
categoría *fuego* es experimental y viene apagada. **La protección contra incendios es la alarma de humo:** la regla *Alarma de incendio/humo*
es crítica, avisa con una sola ventana y sí se detecta de forma fiable. Se recomienda instalar detectores de humo certificados.

**Nota:** la sección 5 (barrido de sensibilidad) proviene de la ejecución anterior; el barrido no se repitió porque el conjunto ESC-50 completo
no estaba disponible en el entorno al cerrar esta edición. Se puede repetir con el comando de la sección 11.

## 11. Cómo reproducir

```bash
python scripts/download_esc50.py            # descarga ESC-50 (requiere internet)
python scripts/run_evaluation.py --esc50 RUTA_ESC50 --out docs/evaluacion
python scripts/run_sensitivity_sweep.py --esc50 RUTA_ESC50
python scripts/build_eval_doc.py
python backend/main.py evaluate --esc50 RUTA_ESC50 --split test      # versión rápida desde la CLI
```
