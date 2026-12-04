# Frontend

- `web/`: aplicación web compartida, componentes, estilos y recursos PWA.
- `desktop/gui/`: ventana PySide6 y su interfaz clásica; conserva los imports `alertasilente.gui`.
- `movil/`: contenedor Android de Capacitor y herramientas de compilación.
- `android/`: implementación Kotlin nativa y vectores de prueba.

La web es servida por el backend y también se empaqueta en la app móvil. Consulta `../docs/ARQUITECTURA.md`.
