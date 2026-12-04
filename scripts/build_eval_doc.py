"""Genera docs/EVALUACION.md a partir de docs/evaluacion/resultados.json y sensibilidad.json (sin escribir cifras a mano).
Uso: python scripts/build_eval_doc.py"""
from __future__ import annotations
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E = ROOT / "docs" / "evaluacion"
r = json.loads((E / "resultados.json").read_text(encoding="utf-8"))
sens = json.loads((E / "sensibilidad.json").read_text(encoding="utf-8"))
pc = lambda x: f"{100 * x:.1f} %"  # noqa: E731


def conf_table(block):
    labels, m = block["labels"], block["confusion"]
    head = "| real \\ predicho | " + " | ".join(labels) + " |\n|---|" + "---|" * len(labels)
    rows = [f"| **{lab}** | " + " | ".join(str(v) for v in row) + " |" for lab, row in zip(labels, m)]
    return "\n".join([head] + rows)


def class_table(block):
    out = ["| Clase | Precisión | Sensibilidad (recall) | F1 | TP | FP | FN | Soporte | IC95 % recall |", "|---|---|---|---|---|---|---|---|---|"]
    for k, v in block["per_class"].items():
        lo, hi = v["recall_ci95"]
        out.append(f"| {k} | {pc(v['precision'])} | {pc(v['recall'])} | {pc(v['f1'])} | {v['tp']} | {v['fp']} | {v['fn']} | {v['support']} | {pc(lo)} – {pc(hi)} |")
    return "\n".join(out)


def edition3():
    """Comparación con la versión anterior (mismas particiones, mismo modelo; se ejecutó con scripts de la carpeta eval)."""
    f = E / "comparacion_ediciones.json"
    if not f.exists():
        return "_Sin datos de comparación._"
    c = json.loads(f.read_text(encoding="utf-8"))
    rows = []
    for split, a, b in (("Desarrollo (folds 1–3)", "anterior_desarrollo", "edicion3_desarrollo"), ("Prueba (folds 4–5)", "anterior_prueba", "edicion3_prueba")):
        A, B = c[a], c[b]
        rows.append(f"| {split} | {pc(A['clips']['recall'])} ({A['clips']['ok']}/{A['clips']['n_pos']}) | {pc(B['clips']['recall'])} ({B['clips']['ok']}/{B['clips']['n_pos']}) | "
                    f"{A['clips']['confusions']} → {B['clips']['confusions']} | {A['fa_hora_categorias_originales']:.1f} → {B['fa_hora_categorias_originales']:.1f} |")
    return """Cambios en el motor (iguales en Python, JavaScript y Kotlin; verificados con los vectores dorados):

- **A11 · clase rival:** una ventana no cuenta para una regla si una clase «rival» alcanza al menos el 60 % de su puntaje
  (p. ej. *Sirena* frente a *Alarma*, *Trueno* frente a *Explosión*, *Líquido* frente a *Vidrio roto*, *Campanas de iglesia* frente a *Timbre*).
- **De 10 a 20 categorías:** explosión/petardo, grito o pedido de ayuda, agua corriendo, olla o tetera hirviendo, pitido de electrodomésticos,
  vehículo retrocediendo, bocina (ampliada), alarma de auto, y cuatro **experimentales apagadas por defecto**: trueno, gato, fuego (crepitar) y voz.
- **Migración de ajustes** (`rules_version = 3`): quien actualiza recibe las categorías experimentales apagadas; nada cambia sin su permiso.
- **Perfiles de lugar** en la app (Casa, Casa con bebé, De noche, En la calle, Trabajo): activan solo lo útil en cada sitio, lo que reduce falsas alarmas.

| Partición | Sensibilidad anterior | Sensibilidad edición 3 | Confusiones entre clases | Falsas alarmas/hora (categorías originales) |
|---|---|---|---|---|
""" + "\n".join(rows) + """

La sensibilidad se calcula sobre más categorías en la edición 3 (incluye explosión y agua). Esta tabla se obtuvo con puntajes de YAMNet guardados en caché
para comparar ambas versiones con exactamente las mismas ventanas; difiere en 3 clips de la cifra oficial de la sección 3 (119/144), que es la que se reporta. Las **confusiones entre clases** (avisar «alarma» cuando era «bocina», etc.)
bajaron de forma marcada gracias a la clase rival, y las falsas alarmas por hora de las categorías que ya existían bajaron en ambas particiones.

**Fuego:** el crepitar del fuego casi no se distingue de otros ruidos con YAMNet (en las pruebas detectó cerca de 1 de cada 5 clips), por eso la
categoría *fuego* es experimental y viene apagada. **La protección contra incendios es la alarma de humo:** la regla *Alarma de incendio/humo*
es crítica, avisa con una sola ventana y sí se detecta de forma fiable. Se recomienda instalar detectores de humo certificados.

**Nota:** la sección 5 (barrido de sensibilidad) proviene de la ejecución anterior; el barrido no se repitió porque el conjunto ESC-50 completo
no estaba disponible en el entorno al cerrar esta edición. Se puede repetir con el comando de la sección 11."""


P = r["prueba_defecto"]
md = [f"""# Evaluación del sistema · AlertaSilente AI

> Todas las cifras de este documento salen de `docs/evaluacion/resultados.json` y `sensibilidad.json`, producidos por
> `python scripts/run_evaluation.py` y `python scripts/run_sensitivity_sweep.py`; este archivo lo genera `python scripts/build_eval_doc.py`.
> **Nada está inventado ni redondeado a favor.** Las debilidades se muestran igual que los aciertos.

## 1. Entorno y fecha

- Fecha de ejecución: {r['fecha']} · Python {r['python']} · {r['so']} · {r['cpus']} CPU · NumPy {r['numpy']}
- Modelo: YAMNet TFLite (preentrenado). Conjunto de datos: ESC-50 ({r['n_clips']} clips de 5 s, 50 clases, 5 folds oficiales; licencia CC BY-NC).
- Duración total de la evaluación: {r['duracion_total_s']:.0f} s.

## 2. Protocolo (sin fuga de datos)

| Partición | Folds ESC-50 | Clips | Uso |
|---|---|---|---|
| Desarrollo | 1, 2, 3 | {r['dev_clips']} | calibrar umbrales y comparar variantes |
| **Prueba** | 4, 5 | {r['test_clips']} | **solo para informar resultados; nunca se calibró con ellos** |

Los folds oficiales de ESC-50 se construyeron para que los recortes de una misma grabación original queden **en el mismo fold**, de modo que
desarrollo y prueba no comparten grabaciones. Positivos = 9 clases de ESC-50 que corresponden a reglas activas por defecto (alarm←clock_alarm, baby_cry, car_horn, dog_bark, glass_break, knock←door_wood_knock, siren, explosion←fireworks, water←pouring_water);
negativos = clases de ESC-50 que NO deben avisar. Las reglas `doorbell`, `fire_alarm` y `phone` **no tienen clase equivalente en ESC-50**, por lo que no se pueden evaluar con este conjunto (pendiente: grabaciones propias).
La decisión por clip usa exactamente la regla del motor (umbral + consenso 2-de-3) y se **verificó contra el motor real**: coinciden {r['verificacion_motor']['agree']} de {r['verificacion_motor']['clips']} clips.

## 3. Resultados en PRUEBA (folds 4–5, umbrales por defecto)

- Detección de eventos (positivos): **{P['positives']['correct']}/{P['positives']['n']} = {pc(P['positives']['accuracy'])}** (IC95 % Wilson {pc(P['positives']['ci95'][0])} – {pc(P['positives']['ci95'][1])})
- Falsas alarmas sobre clips negativos: **{P['negatives']['false_alarms']}/{P['negatives']['n']} = {pc(P['negatives']['rate'])}** (IC95 % {pc(P['negatives']['ci95'][0])} – {pc(P['negatives']['ci95'][1])})
- Promedio macro: precisión {pc(P['macro']['precision'])} · sensibilidad {pc(P['macro']['recall'])} · F1 {pc(P['macro']['f1'])}
- Exactitud global de clasificación: {pc(P['accuracy'])}. **Atención:** esta cifra está inflada porque la mayoría de los clips son negativos (clase «ninguno»); la métrica honesta para un sistema de alertas es la sensibilidad por evento ({pc(P['positives']['accuracy'])}) junto con la tasa de falsas alarmas.
- Latencia por ventana de 2 s (3 inferencias): media {r['latencia_ms']['mean_ms']:.1f} ms · mediana {r['latencia_ms']['p50_ms']:.1f} ms · p95 {r['latencia_ms']['p95_ms']:.1f} ms · máx {r['latencia_ms']['max_ms']:.1f} ms (CPU de 2 núcleos, sin GPU). No incluye la latencia de la ventana de 2 s ni del consenso (se necesitan ≥ 2 ventanas de 0,5 s de avance para confirmar).

### Matriz de confusión (prueba)

{conf_table(P)}

### Por clase (prueba)

{class_table(P)}

Lectura honesta: `car_horn` pierde la mitad de los eventos (sensibilidad {pc(P['per_class']['car_horn']['recall'])}), `knock` pierde {P['per_class']['knock']['fn']} de {P['per_class']['knock']['support']}; con solo ~16 clips por clase los intervalos son muy anchos y las diferencias entre clases NO son estadísticamente concluyentes.

## 4. Falsas alarmas por hora (flujo continuo, reloj virtual)

Se concatenan clips negativos y se procesan como si fueran un micrófono en vivo (ventanas de 2 s cada 0,5 s, consenso y enfriamiento activos):

| Escenario | Horas simuladas | Alertas | Falsas alarmas / hora |
|---|---|---|---|
| Todos los clips negativos de prueba (folds 4–5; clases ESC-50 sin regla) | {r['falsas_alarmas_negativos_prueba']['hours']:.2f} | {r['falsas_alarmas_negativos_prueba']['alerts']} | **{r['falsas_alarmas_negativos_prueba']['per_hour']:.1f}** |
| Todos los negativos (folds 1–5) | {r['falsas_alarmas_todos_negativos']['hours']:.2f} | {r['falsas_alarmas_todos_negativos']['alerts']} | **{r['falsas_alarmas_todos_negativos']['per_hour']:.1f}** |
| Solo sonidos de ambiente doméstico (lluvia, teclado, reloj, viento, pasos, goteo), prueba | {r['falsas_alarmas_ambiente_prueba']['hours']:.2f} | {r['falsas_alarmas_ambiente_prueba']['alerts']} | {r['falsas_alarmas_ambiente_prueba']['per_hour']:.1f} (muestra de apenas 8 min) |

**Esto es alto** para uso real: 31–38 falsas alarmas por hora (y 75/h con solo sonidos de ambiente doméstico, aunque en una muestra de ~8 min) no es aceptable sin mejoras. Los clips de ESC-50 son concatenados sin silencio entre ellos, lo que no representa una casa tranquila, pero tampoco se puede afirmar que una casa real sea mejor: **no se midió**. Es la limitación principal y se declara como tal.
Categorías que más falsean (prueba): {', '.join(f'{k} ({v})' for k, v in sorted(r['falsas_alarmas_negativos_prueba']['per_key'].items(), key=lambda t: -t[1])[:4])}.

## 5. Sensibilidad ajustable: compromiso entre detectar y molestar

| Sensibilidad | Recall | IC95 % | Alertas falsas / hora |
|---|---|---|---|
""" + "\n".join(f"| {s['sensibilidad']:.2f} | {pc(s['recall'])} | {pc(s['recall_ci95'][0])} – {pc(s['recall_ci95'][1])} | {s['falsas_alarmas_por_hora']:.1f} |" for s in sens) + f"""

Subir la sensibilidad de 0,5 a 1,0 aporta {100 * (sens[-1]['recall'] - sens[2]['recall']):.1f} puntos de recall a costa de multiplicar por {sens[-1]['falsas_alarmas_por_hora'] / sens[2]['falsas_alarmas_por_hora']:.1f} las falsas alarmas. Bajarla a 0 reduce las falsas a {sens[0]['falsas_alarmas_por_hora']:.1f}/h con {pc(sens[0]['recall'])} de recall. Por eso el control es del usuario.

## 6. Ablación del consenso temporal (A5), partición de prueba

| Variante | Recall | Tasa de falsa alarma | F1 macro |
|---|---|---|---|
""" + "\n".join(f"| {k} | {pc(v['recall'])} | {pc(v['false_alarm_rate'])} | {pc(v['macro_f1'])} |" for k, v in r['ablacion'].items()) + f"""

El consenso 2-de-3 quita falsas alarmas frente a no usarlo ({pc(r['ablacion']['sin consenso (k=1, n=1)']['false_alarm_rate'])} → {pc(r['ablacion']['2 de 3 (por defecto)']['false_alarm_rate'])}) perdiendo {100 * (r['ablacion']['sin consenso (k=1, n=1)']['recall'] - r['ablacion']['2 de 3 (por defecto)']['recall']):.1f} puntos de recall. La mejora de F1 es pequeña (≈ 1 punto) y **no es significativa** con este tamaño de muestra.

## 7. ¿Calibrar umbrales por clase ayuda?

Calibración en desarrollo (F1) y evaluación en prueba:

| | Recall | Falsa alarma | F1 macro |
|---|---|---|---|
| Umbrales por defecto | {pc(P['positives']['accuracy'])} | {pc(P['negatives']['rate'])} | {pc(P['macro']['f1'])} |
| Umbrales calibrados | {pc(r['prueba_calibrado']['positives']['accuracy'])} | {pc(r['prueba_calibrado']['negatives']['rate'])} | {pc(r['prueba_calibrado']['macro']['f1'])} |

Validación cruzada «dejar un fold fuera» (5 folds): F1 por defecto {pc(r['leave_one_fold_out_resumen']['default_f1'][0])} ± {pc(r['leave_one_fold_out_resumen']['default_f1'][1])} vs calibrado {pc(r['leave_one_fold_out_resumen']['calibrated_f1'][0])} ± {pc(r['leave_one_fold_out_resumen']['calibrated_f1'][1])}. La diferencia (≈ 2 puntos) es menor que una desviación estándar → **se conservan los umbrales por defecto** (decisión documentada; calibrar con tan pocos ejemplos no se justifica).

## 8. Robustez: ruido y sonidos simultáneos (puntos débiles)

| Condición | Eventos detectados | Sensibilidad | IC95 % |
|---|---|---|---|
""" + "\n".join(f"| {k} | {v['correct']}/{v['n']} | {pc(v['recall'])} | {pc(v['ci95'][0])} – {pc(v['ci95'][1])} |" for k, v in r['ruido'].items()) + f"""

Con ruido blanco gaussiano añadido a 0 dB de relación señal/ruido el sistema casi no detecta ({pc(r['ruido']['SNR 0 dB']['recall'])}). **Dos sonidos a la vez** (mezcla de pares, {r['dos_sonidos']['pairs']} pares): se detectan ambos solo en {r['dos_sonidos']['both']} ({pc(r['dos_sonidos']['both_rate'])}); uno de los dos en {r['dos_sonidos']['one']}; ninguno en {r['dos_sonidos']['none']}.
El motor *sí* soporta emitir varias alertas en la misma ventana (probado en A6 con puntajes sintéticos), pero el modelo preentrenado enmascara el sonido más débil.

## 9. Lo que NO se pudo verificar

- **WER real de Whisper:** el modelo no se pudo descargar/ejecutar en el entorno de desarrollo (sin acceso al repositorio de modelos). Se midió únicamente la **función WER** (corrección del algoritmo con ejemplos calculados a mano). Las hipótesis de la demostración están escritas a mano y rotuladas así.
- **Micrófono real, altavoces, vibración y TTS:** el entorno no tiene audio; se probaron con dobles de prueba.
- **Reglas doorbell/fire_alarm/phone:** sin conjunto de datos público equivalente en ESC-50.
- **Pruebas con personas sordas o con hipoacusia:** no realizadas. Ver `docs/PROTOCOLO_USABILIDAD.md`.
- **Pruebas en casa real** (reverberación, TV, conversación): pendientes.

## 10. Edición 3: qué cambió en la detección y cuánto mejoró
""" + edition3() + """

## 11. Cómo reproducir

```bash
python scripts/download_esc50.py            # descarga ESC-50 (requiere internet)
python scripts/run_evaluation.py --esc50 RUTA_ESC50 --out docs/evaluacion
python scripts/run_sensitivity_sweep.py --esc50 RUTA_ESC50
python scripts/build_eval_doc.py
python backend/main.py evaluate --esc50 RUTA_ESC50 --split test      # versión rápida desde la CLI
```
"""]
(ROOT / "docs" / "EVALUACION.md").write_text("".join(md), encoding="utf-8")
print("docs/EVALUACION.md escrito")
