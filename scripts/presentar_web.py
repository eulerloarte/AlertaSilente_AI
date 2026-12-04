"""Presentación local con Python estándar. No expone archivos personales en la red."""
import functools
import http.server
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class StaticApp(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".mjs":"text/javascript",".js":"text/javascript",".wasm":"application/wasm"}
    def do_GET(self):
        if self.path.split("?")[0] == "/api/hello":
            self.send_response(200)
            self.send_header("Content-Type","application/json")
            self.end_headers()
            self.wfile.write(b"{}")
            return
        super().do_GET()

class LocalServer(http.server.ThreadingHTTPServer):
    request_queue_size = 64

def main():
    app=functools.partial(StaticApp,directory=str(ROOT/"frontend"/"web"))
    try:
        server=LocalServer(("127.0.0.1",8767),app)
    except OSError as exc:
        print(f"No se pudo abrir el puerto 8767. Cierra otra presentación que lo esté usando. {exc}")
        return 1
    url="http://127.0.0.1:8767"
    print(f"Presentación local: {url}\nCrea una cuenta en este navegador. Para salas compartidas usa python backend/main.py web --lan.\nCtrl+C cierra el servidor.")
    threading.Timer(.25,lambda:webbrowser.open(url)).start()
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
    return 0

if __name__=="__main__":raise SystemExit(main())
