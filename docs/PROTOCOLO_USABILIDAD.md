# Protocolo de pruebas de usabilidad y accesibilidad (PENDIENTE DE EJECUTAR)

> **Estado: no ejecutado.** Este documento es el procedimiento para hacerlo. Hasta que existan datos reales no se debe afirmar que el sistema fue validado con personas sordas.

## 1. Objetivo
Medir si personas sordas o con hipoacusia pueden (a) configurar la aplicación, (b) percibir y entender una alerta a tiempo y (c) confiar en ella.

## 2. Ética y consentimiento
- Participación voluntaria, mayores de edad, con consentimiento informado escrito: objetivo, duración (~30 min), qué se registra, derecho a retirarse sin consecuencias.
- No se graba audio ni video identificable; los datos se anonimizan (P1, P2…). Las respuestas se guardan sin nombre.
- Contar con intérprete de lengua de señas o medios escritos/visuales cuando haga falta; el material debe estar en español claro.
- Consultar con la facultad si se requiere aprobación de un comité antes de trabajar con personas.

## 3. Participantes
Mínimo 5 para una exploración cualitativa (con 5 se detecta la mayoría de problemas graves de usabilidad); indicar: grado de pérdida auditiva (autoinformado), uso de apoyos, familiaridad con tecnología. **Si no se consigue ningún participante, el informe debe decir «sin pruebas con usuarios».**

## 4. Tareas (modo simulación, sin riesgo)
| # | Tarea | Éxito |
|---|---|---|
| T1 | Abrir la aplicación e iniciar el monitoreo | sin ayuda < 1 min |
| T2 | Identificar si el micrófono está encendido | respuesta correcta |
| T3 | Pulsar «Simular timbre» y decir qué pasó, cuán importante es y cuán confiable | descripción correcta |
| T4 | Aumentar el tamaño de letra y activar alto contraste | completado |
| T5 | Apagar el micrófono | < 10 s |
| T6 | Mirar una alerta crítica y una de prioridad baja y distinguirlas **sin usar el color** | correcto |
| T7 | Buscar «timbre» en el historial | encontrado |

## 5. Medidas
- Tasa de éxito y tiempo por tarea; errores y ayudas solicitadas.
- **SUS** (System Usability Scale, 10 preguntas 1–5): `python backend/main.py sus 4 2 5 1 4 2 5 1 4 2` calcula el puntaje (0–100; 68 = promedio de referencia).
- Preguntas abiertas: ¿Qué te confundió? ¿Confiarías en este aviso para…? ¿Qué falta?
- Para vibración/luz: pregunta de percepción (¿la notaste? ¿te molestó?). Precaución con personas fotosensibles: ofrecer desactivar la luz antes de empezar.

## 6. Análisis y reporte
Tabla por participante y tarea, SUS promedio con rango, lista priorizada de problemas, cambios hechos. **Con n < 10 los porcentajes no son concluyentes; reportar números absolutos.**

## 7. Plantilla de consentimiento (resumen)
«Acepto participar voluntariamente en una prueba de una aplicación de alertas sonoras visuales. Entiendo que no se grabará mi voz ni imagen, que puedo detenerme cuando quiera y que mis respuestas serán anónimas. Fecha / firma.»
