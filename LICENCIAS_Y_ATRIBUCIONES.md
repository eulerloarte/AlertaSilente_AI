# Licencias y atribuciones

## Materiales incluidos en este paquete
| Material | Origen | Licencia |
|---|---|---|
| `backend/models/yamnet.tflite` (y copia en `frontend/android/app/src/main/assets/`), `backend/models/yamnet_class_map.csv` | YAMNet (Google, entrenado con AudioSet). Copia TFLite tomada del repositorio `dengrenhao/Yamnet_tflite`; mapa de clases de `tensorflow/models` | Apache 2.0 |
| `backend/samples/esc50_mini/`, `backend/samples/custom_demo/` | Subconjunto de **ESC-50** (K. J. Piczak, «ESC: Dataset for Environmental Sound Classification», ACM Multimedia 2015). Los clips provienen de freesound.org con licencias Creative Commons de sus autores | CC BY-NC 3.0 (**solo uso no comercial**; https://github.com/karolpiczak/ESC-50) |
| `backend/samples/frase_demo_es.wav` | Generado con espeak-ng (voz sintética) | GPL (solo el audio generado) |
| `backend/models/face/face_detection_yunet_2023mar.onnx`, `backend/models/face/face_recognition_sface_2021dec_int8.onnx` (y copias en `frontend/web/model/face/`) | Detector YuNet (Shiqi Yu et al.) y reconocedor SFace (Zhong et al., «SFace: Sigmoid-Constrained Hypersphere Loss for Robust Face Recognition», IEEE TIP 2021), en el formato de OpenCV Zoo | YuNet: MIT · SFace: Apache 2.0 (https://github.com/opencv/opencv_zoo) |
| `frontend/web/vendor/ort/*` (ONNX Runtime Web 1.22.0: `ort.wasm.min.mjs`, `ort-wasm-simd-threaded.mjs/.wasm`) | Microsoft, paquete `onnxruntime-web` | MIT (https://github.com/microsoft/onnxruntime). Se redistribuye sin modificar |
| Código en `backend/alertasilente/`, `frontend/android/`, `tests/`, `scripts/` | Este proyecto | Uso académico |

## No incluido, se descarga aparte
- **ESC-50 completo (≈ 600 MB):** `python scripts/download_esc50.py` — mismos términos CC BY-NC. Se usó para la evaluación de `docs/EVALUACION.md`; no se redistribuye en el ZIP.
- **Capacitor** (`frontend/movil/`, MIT, Ionic), **OpenCV** (`opencv-python-headless`, Apache 2.0) y **onnxruntime-web** se instalan o descargan con npm/pip; conservan sus licencias.
- **Whisper / faster-whisper** (MIT, el modelo lo descarga el usuario), **pyttsx3**, **sounddevice**, **PySide6** (LGPL) y demás dependencias de `requirements*.txt` conservan sus licencias.

Por la licencia CC BY-NC de ESC-50, este paquete es para fines educativos y de investigación, no comerciales. Cita ESC-50 y YAMNet en tu informe (ver bibliografía en `docs/INFORME_ACADEMICO.md`).

Los modelos de rostro **no se entrenaron con datos de este proyecto** y no se midió su desempeño con una población propia (ver `docs/RECONOCIMIENTO_FACIAL.md`). Las dos fotos de `tests/data/faces/` son solo para las pruebas automáticas y no forman parte de la aplicación: `eileen.jpg` viene de `skimage.data.astronaut()` (scikit-image; foto de la astronauta de la NASA Eileen Collins) y `grace.jpg` de `matplotlib.cbook.get_sample_data('grace_hopper.jpg')`. Si vas a redistribuir el proyecto, revisa sus condiciones de uso o bórralas (las pruebas de rostro dejarán de ejecutarse).

## Identificación opcional de voz
CAM++ VoxCeleb (3D-Speaker, Alibaba Tongyi Lab), distribución ONNX de sherpa-onnx. Apache License 2.0.
Origen: https://huggingface.co/csukuangfj/speaker-embedding-models/tree/0743f301363dec56491a490f6d6cbc9d67f9a3bf
Archivo original 3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx, incluido como backend/models/campplus.onnx.
SHA-256 357a834f702b80161e5b981182c038e18553c1f2ca752ed6cec2052365d4129b.

## Lectura de turnos
Tesseract.js 5.1.1, tesseract.js-core 5.1.0 y datos eng 1.0.0. Paquetes obtenidos del registro npm y verificados con su integridad publicada. Licencias de los motores en frontend/web/vendor/ocr. Datos de tessdata_best (Apache-2.0).

## Lector de códigos QR
jsQR (Cosmo Wolfe, distribución npm `jsqr`), Apache License 2.0, en `frontend/web/vendor/qr/jsQR.js` con su licencia en `frontend/web/vendor/qr/LICENSE.txt`.
Se usa solo cuando el navegador no tiene `BarcodeDetector` (por ejemplo, Safari y Firefox). Los códigos QR que muestra la PC se generan con **segno** (BSD-3-Clause).
