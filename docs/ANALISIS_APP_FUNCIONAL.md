# Cómo debe ser una aplicación funcional de alertas para personas sordas

Análisis de producto y arquitectura de AlertaSilente AI (edición 3). Separa lo que **ya cumple** el proyecto, lo que **cumple a medias** y lo que
**falta**, con criterios medibles. Las cifras salen de `docs/EVALUACION.md`; nada se supone.

---

## 1. Qué significa «funcional» aquí

Para una persona sorda, AlertaSilente reemplaza un sentido en momentos concretos: alguien toca la puerta, suena la alarma de humo, llora el bebé.
Una aplicación funcional cumple cinco condiciones a la vez:

1. **Avisa de lo importante.** No se pierde una alarma de humo ni un llanto. Esta es la condición más importante.
2. **No molesta con falsos avisos.** Si avisa sin motivo muchas veces, la persona deja de mirar o la apaga, y entonces la condición 1 tampoco se cumple.
3. **Se entiende sin oír y sin leer mucho.** El aviso se entiende en un segundo: icono, palabra, color, vibración y destello.
4. **No depende de saber informática.** Nada de direcciones IP, puertos ni certificados explicados con jerga.
5. **Es honesta y protege la privacidad.** Dice qué no puede hacer, no graba audio y no envía datos fuera de la casa.

Las dos primeras condiciones chocan entre sí: con más sensibilidad hay más falsas alarmas. El trabajo de diseño consiste en **mover la curva**, no en
elegir un punto de ella. Así se hizo en esta edición: la clase rival, los perfiles de lugar y el consenso por categoría.

---

## 2. La detección, que es la función principal

### 2.1 Requisitos de una detección funcional

| Requisito | Criterio medible | Estado en la edición 3 |
|---|---|---|
| Sensibilidad en sonidos críticos (humo, incendio, llanto, vidrio, grito) | ≥ 95 % por categoría, con grabaciones reales de casa | Llanto 15/16 y vidrio 11/16 en ESC-50 de prueba. **Humo y timbre no se pueden medir con ESC-50.** Cumple a medias |
| Sensibilidad general | ≥ 85 % por evento | 82,6 % (IC95 % 75,6–88,0 %); 88,2 % con umbrales calibrados. Cumple a medias |
| Falsas alarmas | ≤ 2 por hora en una casa típica, con el perfil de lugar | 35,5 por hora en el flujo de negativos de ESC-50, que es un peor caso (ladridos, motores, lluvia seguidos). No cumple; es la principal debilidad |
| Confusiones entre categorías | Avisar «alarma» cuando era «bocina» confunde más que no avisar | 32 → 7 en prueba gracias a A11. Cumple |
| Latencia | Aviso en menos de 2 s desde que empieza el sonido | Inferencia de 3,7 ms; el retraso real lo ponen la ventana de 2 s y el consenso (0,5–1,5 s). Cumple |
| Prioridad | Lo crítico interrumpe; lo leve no | Cuatro niveles; lo crítico se confirma con una sola ventana, pasa al frente de la cola y no se cierra solo. Cumple |
| Robustez al ruido | Detectar con TV o conversación de fondo | 59,7 % a 20 dB de relación señal/ruido y 9 % a 0 dB. No cumple. La edición 4 añade el perfil del ruido de fondo por lugar (A15), que ayuda con el ruido **constante**; no está medido con ESC-50 |
| Sonidos simultáneos | Avisar de ambos | Solo en el 10 % de los pares. No cumple (es un límite de YAMNet) |
| Fallo seguro | Si el micrófono se corta, la persona lo sabe | Vigilancia de muestras: aviso «Escucha interrumpida» y estado «En pausa». Cumple |

### 2.2 El caso del fuego: qué debe hacer una app seria

El crepitar del fuego **no se detecta de forma fiable** con un modelo general: en las pruebas se detectó en cerca de 1 de cada 5 clips, y cuando un
incendio ya cruje, la persona necesitaba el aviso antes. Por eso:

* La categoría «fuego» es **experimental y viene apagada**. Ofrecerla encendida daría una falsa sensación de seguridad.
* La protección real es la **alarma de humo**. La regla «Alarma de incendio/humo» es crítica, se confirma con una sola ventana y no se cierra sola.
* **Recomendación de mayor impacto (no implementada todavía):** un detector del **patrón temporal T3** de las alarmas de humo (norma ISO 8201 /
  NFPA 72: tres pitidos de 0,5 s con pausas de 0,5 s y luego 1,5 s de silencio, en 3–3,5 kHz) y del patrón **T4** de las alarmas de monóxido de carbono.
  Es un algoritmo de procesamiento de señal clásico (energía en banda + autocorrelación del ritmo): no depende de YAMNet, funciona con ruido y se puede
  probar con señales sintéticas. Debería ser la próxima regla crítica (A12).
* Además conviene integrarse con **detectores de humo conectados** (Zigbee/Wi-Fi) cuando existan en la casa, y recomendar alarmas con luz estroboscópica
  certificadas para personas sordas. La app es un complemento: nunca debe presentarse como el sistema principal.

### 2.3 Cómo bajar las falsas alarmas (orden recomendado)

1. **Perfil de lugar (hecho).** «De noche» activa solo 9 sonidos urgentes y «En la calle» solo los de tráfico. Es la palanca más barata.
2. **Clase rival (hecho).** Elimina la mayoría de las confusiones.
3. **Corrección de la persona (hecho, edición 4 · A14).** «Era ese sonido / Falsa alarma» ajusta solo el umbral de ese
   sonido (+0,03 por falsa alarma, hasta +0,15, con olvido gradual) y nunca el de las alarmas críticas. Se ve y se deshace en
   Ajustes → «Aprendizaje de tu casa».
4. **Sonidos propios (hecho).** El timbre de *tu* casa se aprende con 3 ejemplos y 3 de fondo, y se valida antes de usarlo.
5. **Grabaciones reales para calibrar (falta).** ESC-50 no tiene timbres, alarmas de humo ni teléfonos. Hace falta un pequeño conjunto propio
   (10 casas × 10 sonidos) con permiso de las familias, partido en desarrollo y prueba igual que ESC-50.

---

## 3. Arquitectura: una sola verdad

El problema de origen era la **desincronización**: la PC tenía pantallas Qt, el teléfono otras en HTML y el APK otras más. Cada función nueva
llegaba a un solo lugar. Una app funcional tiene:

* **Una interfaz** (`web/`) que se muestra en la ventana de escritorio, en el navegador del teléfono y dentro del APK. Lo que se arregla una vez se
  arregla en todos lados.
* **Una lógica de alertas con tres implementaciones verificadas** (Python, JavaScript y Kotlin), porque cada plataforma escucha por su cuenta. La paridad
  no se confía: se comprueba con **vectores dorados** (104 escenarios, 1 424 pasos idénticos en los tres lenguajes desde la edición 4) en cada ejecución de las pruebas.
* **Un servidor anfitrión en la PC** con dos puertas: `127.0.0.1` para la propia ventana, con permisos de micrófono, voz y sonidos propios, y una puerta
  HTTPS en la red local para los teléfonos, que se abre con un interruptor y comparte salas y sesiones. Las funciones de la PC (`/api/host/*`) solo
  responden a la PC.
* **Tiempo real con un canal simple** (SSE por sala y por dispositivo) y polling de respaldo. Es suficiente para una casa o un aula y no necesita
  servidores externos.
* **SQLite con migraciones** y ajustes versionados (`rules_version`): actualizar nunca cambia el comportamiento sin permiso.

```
 Teléfono (PWA / APK) ──HTTPS LAN──┐
                                   ├── AlertaWebServer (salas, turnos, cuentas, alertas, SSE) ── SQLite
 Ventana de la PC ──127.0.0.1──────┘          │
                                              └── Services: micrófono → YAMNet → motor A4–A11 → avisos (pantalla, ntfy, foco, teléfonos)
```

---

## 4. Experiencia para personas sordas e hipoacúsicas

Principios que una app funcional debe cumplir, y cómo se aplican aquí:

| Principio | Aplicación |
|---|---|
| **Lo visual primero y redundante** | Cada aviso usa icono, palabra, color, barras de prioridad, destello y vibración con un patrón por prioridad. Nunca solo color. |
| **Leer poco** | Botones con verbo y resultado («Crear sala rápida · Te damos un código de 4 números»); un paso por pantalla en los flujos. |
| **Tiempo para leer** | Los avisos críticos no se cierran solos; los subtítulos se pueden pausar para releer. |
| **Estados constantes** | Verde = listo, amarillo = te toca o alguien pide la palabra, azul = en curso, rojo = peligro. El mismo código de color en salas, turnos y dispositivos. |
| **Tocar en vez de escribir** | Teclado grande de 4 dígitos, QR, frases rápidas, perfiles en tarjetas. |
| **Que el grupo oyente también se entere** | «Quiero hablar» suena y se dice en voz alta en los demás equipos; «Decirlo en voz alta» lee la respuesta. La persona sorda no tiene que interrumpir con la voz. |
| **Ritmo de conversación accesible** | Modo «Por turnos»: un micrófono a la vez, cola de manos, «Ceder la palabra». Es la regla de oro de las reuniones accesibles: una persona habla y las demás miran. |
| **Motivación sin infantilizar** | Bienvenida de 4 pasos y misiones con progreso; desaparecen solas cuando ya no hacen falta. |
| **Accesibilidad técnica** | Contraste alto, letra de 0,8× a 2×, objetivos de 48 px o más, movimiento reducido según el sistema, `aria-live` en chat y avisos, foco visible. |

Lo que falta: **lengua de señas**. Los videos personales en LSP existen, pero una app plenamente funcional para la comunidad sorda debería tener
la interfaz explicada en video de LSP (pocos clips cortos) y probarse con intérpretes. Los subtítulos no sustituyen a la lengua de señas para quien
tiene el español como segunda lengua.

---

## 5. Confiabilidad en el día a día

Una app de alertas que funciona en la demostración pero no a las 3 de la mañana no es funcional. Requisitos:

* **Escucha en segundo plano.** En Android lo hace el servicio nativo (`SoundMonitorService`) con la pantalla bloqueada. En el navegador del teléfono
  la escucha se detiene al bloquear: la app lo dice y recomienda el APK o la PC como «oído» de la casa.
* **La PC como oído fijo.** Es la configuración más fiable: micrófono fijo, energía constante y avisos a todos los teléfonos de la casa.
* **Prueba semanal (falta).** Un recordatorio para hacer sonar el timbre o la alarma y confirmar «lo detectó / no lo detectó», como se hace con las
  alarmas de humo. La pantalla «Probar un intento de 8 segundos» ya mide esto; falta convertirlo en rutina.
* **Indicadores de salud (hecho en parte).** Estado «Escuchando / En pausa», «PC conectada / Reconectando», eventos pendientes de enviar.
  Falta avisar en el teléfono si la PC deja de escuchar por más de 5 minutos.
* **Sin internet.** La detección, las salas y los turnos funcionan dentro de la casa sin internet. Solo los subtítulos del navegador del teléfono
  pueden necesitarlo (en la PC, Whisper funciona sin internet).

---

## 6. Privacidad y seguridad

* **El audio nunca se guarda ni sale del equipo.** Solo se guardan la hora, el tipo de sonido y la confianza. Los sonidos propios guardan números que
  describen el sonido, con consentimiento explícito.
* **Retención configurable** (0 a 365 días) y borrado total.
* **Red local**: el acceso de los teléfonos es HTTPS con certificado propio de la PC; las cookies son `HttpOnly` y `SameSite=Strict`; hay CSP y token
  CSRF. Los códigos de sala caducan a las 12 h y bloquean tras 5 intentos fallidos por minuto; una sala se puede cerrar con llave.
* **Cuentas**: la primera es la del administrador y solo se crea desde la PC. Los cambios de detección de la PC requieren administrador.
* **Pendiente:** cifrar en reposo la base de datos si la PC es compartida, y una auditoría de seguridad externa antes de cualquier uso fuera del
  ámbito académico.

---

## 7. Validación con personas: lo que hace funcional a una app

Ninguna métrica de ESC-50 sustituye las pruebas con usuarios. El protocolo está en `docs/PROTOCOLO_USABILIDAD.md`. Criterios propuestos:

| Tarea | Éxito esperado |
|---|---|
| Instalar en el teléfono escaneando el QR de la PC | ≥ 90 % sin ayuda, < 3 min |
| Entender un aviso crítico sin sonido | ≥ 95 % identifica el tipo en < 3 s |
| Unirse a una sala con el código y pedir la palabra | ≥ 90 % sin ayuda |
| Ajustar el perfil a «De noche» | ≥ 90 % en < 1 min |
| SUS (escala de usabilidad) | ≥ 75 |
| Falsas alarmas percibidas en una semana en casa | ≤ 2 por día con el perfil elegido |

Se recomiendan al menos 8 participantes sordos o hipoacúsicos de distintas edades, con intérprete de LSP, y una semana de uso en casa con registro
de «Era ese sonido / Falsa alarma».

---

## 8. Hoja de ruta priorizada

**P0: seguridad de las personas**
1. Detector de patrón **T3/T4** (humo y monóxido de carbono) como regla crítica independiente de YAMNet.
2. Conjunto de grabaciones reales (timbre, humo, teléfono) para medir lo que ESC-50 no cubre.
3. Aviso al teléfono cuando la PC deja de escuchar.

**P1: menos molestias**
4. ~~Ajuste automático y reversible de umbrales con las correcciones de la persona.~~ Hecho en la edición 4 (A14).
5. Horarios por perfil (por ejemplo, «De noche» de 23:00 a 7:00).
6. Prueba semanal guiada.

**P2: comunicación**
7. Interfaz explicada en videos de LSP.
8. Subtítulos de la PC enviados en vivo a la sala (hoy van a la ventana de la PC).
9. Integración con timbres y detectores conectados (Zigbee/Matter) y con luces inteligentes por prioridad.

---

## 9. Lista de aceptación: ¿está lista para usarse en una casa?

- [x] Avisa con pantalla completa, vibración por prioridad y destello; lo crítico no se cierra solo.
- [x] La misma interfaz en PC, navegador y APK; motor de alertas idéntico en tres lenguajes y verificado.
- [x] Teléfonos conectados por QR, sin escribir direcciones.
- [x] Salas con código de 4 números, «Quiero hablar» audible para el grupo y respuesta en voz alta.
- [x] Perfiles de lugar y corrección «Era ese sonido / Falsa alarma».
- [x] El audio no se guarda; retención y borrado configurables.
- [ ] Alarma de humo medida con grabaciones reales y detector T3.
- [ ] Falsas alarmas ≤ 2 por día medidas en casas reales.
- [ ] Pruebas con personas sordas e intérprete.
- [ ] Interfaz en LSP.

**Conclusión:** AlertaSilente ya es un **prototipo funcional y coherente**: una sola interfaz, detección medida con honestidad, comunicación en grupo
accesible y sin tecnicismos. Para ser una **aplicación funcional en una casa real** le faltan tres cosas, en este orden: el detector de patrón de
alarma de humo, la medición con grabaciones reales y la validación con la comunidad sorda.
