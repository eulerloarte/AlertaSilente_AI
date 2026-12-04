# Muestras incluidas

- `esc50_mini/` — 130 clips reales de 5 s (ESC-50): golpes en puerta, sirena, llanto de bebé, alarma de reloj,
  perro, vidrio roto, bocina + ruidos "negativos" (lluvia, teclado, reloj, viento, pasos, gotas).
  Carpeta `audio/` y `meta/esc50.csv` (misma estructura que ESC-50). Folds 1-3 = desarrollo, 4-5 = prueba.
  Uso: `python backend/main.py evaluate --esc50 backend/samples/esc50_mini --split test`
- `custom_demo/` — demostración de sonido propio: `mi_sonido/` (10 clips de una lata abriéndose) y `fondo/` (10 clips de ruido).
  Uso: `python backend/main.py train-custom --name mi_lata --examples backend/samples/custom_demo/mi_sonido --background backend/samples/custom_demo/fondo`
- `frase_demo_es.wav` — frase en español (voz sintética) para probar subtítulos:
  `python backend/main.py transcribe --file backend/samples/frase_demo_es.wav` (requiere descargar Whisper la primera vez).

ESC-50 NO contiene timbres de casa: para ese caso graba tus propios audios (con consentimiento) y úsalos con `train-custom`.
