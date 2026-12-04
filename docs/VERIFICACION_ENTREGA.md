# Verificación de la entrega

La suite de Python terminó con 397 pruebas aprobadas y tres omitidas por falta de TensorFlow, scikit-learn y el ejecutable independiente kotlinc en el entorno de pruebas. La suite de JavaScript registró 108 pruebas aprobadas.

Las comprobaciones en Microsoft Edge incluyeron dos sesiones de sala, mensajes entre cuentas, alertas próximas, lectura OCR y el encuadre facial durante registro e ingreso. La cámara recibió video de prueba. La prueba automatizada del giro utilizó movimiento simulado. Las dos capturas de encuadre están en docs/img/capturas/.

Se compiló el APK de depuración de Capacitor, se verificó su firma v2 y se cotejaron sus recursos web con los de la entrega. Quedan pendientes pruebas con teléfonos físicos de cámara y giro reales, micrófono en segundo plano con pantalla bloqueada, vibración y recepción de notificaciones. La latencia y la atribución de voz en un grupo presencial también requieren evaluación con personas usuarias.
