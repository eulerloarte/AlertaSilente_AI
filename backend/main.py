"""AlertaSilente AI - punto de entrada (línea de comandos).

Uso (ver `python backend/main.py <comando> --help`):
  python backend/main.py gui [--simulate] [--clasica]   ventana de escritorio (misma interfaz que el teléfono)
  python backend/main.py web [--lan] [--port 8443] [--http]   servir la app para el celular (dirección + código QR)
  python backend/main.py cuenta crear|entrar|listar|borrar [--usuario U] [--dictado]   cuentas (usuario/contraseña, con dictado)
  python backend/main.py monitor [--file audio.wav | --demo]
  python backend/main.py demo-algoritmos [--algoritmo A1..A10|todos]
  python backend/main.py config                       configuración interactiva (input/print con validación)
  python backend/main.py doctor [--mic]               diagnóstico del entorno (--mic: prueba real del micrófono)
  python backend/main.py train-custom --name timbre_casa --examples carpeta --background carpeta --consent
  python backend/main.py evaluate --esc50 backend/samples/esc50_mini [--split dev|test|all] [--out informe.md]
  python backend/main.py transcribe --file backend/samples/frase_demo_es.wav
  python backend/main.py wer "frase de referencia" "frase reconocida"
  python backend/main.py history [--text timbre] [--min-priority 3] [--limit 20]
  python backend/main.py stats | export --format csv|json | wipe
  python backend/main.py sus 4 2 5 1 4 2 5 1 4 2
"""
from __future__ import annotations

import argparse
import sys
import time


def cmd_gui(args):
    """Abre la ventana de escritorio. Es la misma interfaz que el teléfono (carpeta web/), servida en esta PC."""
    if args.clasica:                   # pantallas Qt anteriores (solo como respaldo; ya no reciben funciones nuevas)
        from alertasilente.gui.main_window import run_gui
        return run_gui(simulate=args.simulate)
    from alertasilente.gui.desktop import run_desktop
    run_desktop(simulate=args.simulate, port=args.port)


def _read_secret(prompt: str) -> str:
    """Lee una contraseña sin mostrarla. Se puede sustituir en las pruebas."""
    import getpass
    return getpass.getpass(prompt)


def _dictate_field(sv, kind: str, label: str, ask=None, say=print) -> str:
    """Pide un dato por voz. Devuelve '' si no se pudo; la persona puede entonces escribirlo."""
    from alertasilente.dictation import PASSWORD_DICTATION_WARNING, DictationUnavailable, describe_password
    ask = ask or input
    if kind == "password":
        say("AVISO: " + PASSWORD_DICTATION_WARNING)
        if ask("¿Dictar la contraseña de todos modos? (s/N) ").strip().lower() not in ("s", "si", "sí"):
            return ""
    say(f"Escuchando... di el {label}. Puedes decir «arroba», «punto», «guion bajo», «mayúscula».")
    try:
        result = sv.dictate(kind)
    except DictationUnavailable as exc:
        say(f"No se pudo dictar: {exc}")
        return ""
    if not result.value:
        say("No se escuchó nada.")
        return ""
    say(f"Entendido: {describe_password(result.value)}" if kind == "password" else f"Entendido: {result.value}")
    return result.value


def cmd_cuenta(args, ask=None, say=print):
    from alertasilente.accounts import AccountError, AuthError
    from alertasilente.app import Services
    ask = ask or input                 # se busca al llamar (no al definir) para poder sustituirlo en las pruebas
    sv = Services(console=False)
    try:
        if args.accion == "listar":
            users = sv.accounts.list_users()
            say("\n".join(f"{a.username} ({a.role}{'' if a.active else ', desactivada'}"
                          f"{', con rostro' if a.has_face else ''})" for a in users) if users else "No hay cuentas.")
            return 0
        user = args.usuario or ""
        if not user and args.dictado:
            user = _dictate_field(sv, "username", "usuario", ask, say)
        user = user or ask("Usuario: ").strip()
        password = ""
        if args.dictado and args.accion != "borrar":
            password = _dictate_field(sv, "password", "texto de la contraseña", ask, say)
        password = password or _read_secret("Contraseña: ")
        try:
            if args.accion == "crear":
                first = sv.accounts.needs_setup()
                sv.accounts.register(user, password)
                say(f"Cuenta «{user}» creada" + (" como administradora (es la primera)." if first else "."))
            elif args.accion == "entrar":
                sv.accounts.verify(user, password)
                say("Datos correctos.")
            else:                                         # borrar: pide la contraseña para confirmar
                sv.accounts.verify(user, password)
                sv.accounts.delete(user)
                say(f"Cuenta «{user}» eliminada.")
        except (AuthError, AccountError) as exc:
            say(str(exc))
            return 1
        return 0
    finally:
        sv.close()


def cmd_web(args, wait=None):
    """Sirve la app web en la red local. Bloquea hasta Ctrl+C (o hasta que `wait()` termine, en las pruebas)."""
    from alertasilente.app import Services
    from alertasilente.webserver import AlertaWebServer
    sv = Services(console=False)
    server = AlertaWebServer(sv, lan=args.lan, port=args.port, https=not args.http)
    try:
        url = server.start()
        print(f"\nAlertaSilente AI en la red: {url}")
        if args.lan:
            print("Abre esa dirección en el celular (misma red Wi-Fi). Si el navegador avisa del certificado, "
                  "elige «Avanzado» y «Continuar».")
            try:
                import segno
                segno.make(url, error="m").terminal(compact=True)
            except ImportError:
                print("(instala «segno» para ver el código QR aquí: pip install segno)")
        if not sv.accounts.has_accounts():
            print("AVISO: no hay cuentas. La primera que crees será la del administrador: "
                  "python backend/main.py cuenta crear (o abre la aplicación de escritorio).")
        print("Ctrl+C para detener.")
        (wait or _wait_forever)()
    finally:
        server.stop()
        sv.close()
    return 0


def _wait_forever():
    while True:
        time.sleep(1)


def cmd_monitor(args):
    from alertasilente.app import Services
    from alertasilente.audio_io import load_audio
    from alertasilente.pipeline import MonitorPipeline

    sv = Services(simulate=args.demo)
    try:
        if args.file:
            pipe = MonitorPipeline(sv.get_model, sv.engine, sv._emit, sv.recognizer)
            alerts = pipe.run_waveform(load_audio(args.file))
            print(f"\n{len(alerts)} alerta(s) en {args.file}")
        elif args.demo:
            for key in ["doorbell", "knock", "baby_cry", "siren", "fire_alarm"]:
                print(f"--- Escena simulada: {key}")
                sv.simulate_event(key)
                time.sleep(0.2)
        else:
            print("Escuchando... (Ctrl+C para salir)")
            sv.start_monitoring(on_error=lambda e: print("Error:", e))
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass
    finally:
        sv.close()


def cmd_demo(args):
    from alertasilente import demo_algorithms
    demo_algorithms.run(args.algoritmo)


def cmd_config(args):
    from alertasilente.app import Services
    from alertasilente.cli_config import configure_settings
    sv = Services(console=False)
    try:
        new = configure_settings(sv.settings, input, print)
        if new is not sv.settings:
            problems = sv.update_settings(new)
            print("Configuración guardada." if not problems else "No se guardó: " + " ".join(problems))
    finally:
        sv.close()


def cmd_doctor(args):
    from alertasilente.doctor import run_doctor
    return 0 if run_doctor(print, mic=getattr(args, "mic", False)) else 1


def cmd_train(args):
    from alertasilente.app import Services
    sv = Services()
    try:
        if args.consent:
            sv.settings.consent_custom_recording = True
            sv.save_settings()
        sv.add_custom_folder(args.name, args.examples)
        sv.add_custom_folder("__fondo__", args.background)
        stats = sv.train_custom(args.priority, default_background=not args.no_default_background)
    finally:
        sv.close()
    print("Entrenado:", stats)
    if stats["cv_accuracy"] is not None:
        print(f"Exactitud (validación cruzada por ejemplo): {stats['cv_accuracy']:.1%}")
    print("Valida SIEMPRE con grabaciones nuevas antes de confiar en el resultado.")


def cmd_evaluate(args):
    from pathlib import Path
    from alertasilente.alert_engine import AlertEngine
    from alertasilente.classifier import load_default_model
    from alertasilente.config import Settings
    from alertasilente.evaluation import esc50_samples, evaluate_samples, report_to_markdown

    folds = {"dev": {1, 2, 3}, "test": {4, 5}, "all": None}[args.split]
    model, engine = load_default_model(), AlertEngine(Settings())
    result = evaluate_samples(model, engine, esc50_samples(args.esc50, args.max_per_class, folds),
                              confirm=not args.no_confirm)
    md = report_to_markdown(result)
    print(md)
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"\nInforme guardado en {args.out}")


def cmd_transcribe(args):
    from alertasilente.audio_io import load_audio
    from alertasilente.transcription import SpeechTranscriber
    text = SpeechTranscriber(args.model, "es").transcribe(load_audio(args.file))
    print("Subtítulo:", text)


def cmd_wer(args):
    from alertasilente.wer import edit_operations, normalize_text, wer
    ops = edit_operations(normalize_text(args.reference), normalize_text(args.hypothesis))
    print(f"WER = {wer(args.reference, args.hypothesis):.1%}  "
          f"(sustituciones {ops['substitutions']}, eliminaciones {ops['deletions']}, inserciones {ops['insertions']})")


def _with_db(fn):
    from alertasilente.app import Services
    sv = Services(console=False)
    try:
        return fn(sv)
    finally:
        sv.close()


def cmd_history(args):
    def run(sv):
        rows = sv.db.search_events(text=args.text or "", min_priority=args.min_priority, limit=args.limit)
        if not rows:
            print("No hay eventos que coincidan.")
        for r in rows:
            when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["ts"]))
            print(f"{when}  {r['title']:<22} prioridad {r['priority']}  confianza {r['confidence']:.0%}"
                  f"  x{r['repeats']}")
    _with_db(run)


def cmd_stats(args):
    def run(sv):
        stats = sv.db.event_stats()
        if not stats:
            print("Aún no hay eventos.")
        for s in stats:
            lat = f"{s['avg_latency']:.1f} ms" if s["avg_latency"] is not None else "n/d"
            print(f"{s['title']:<22} avisos {s['total']:>4}  detecciones {s['detections']:>4}  "
                  f"confianza media {s['avg_conf']:.0%}  latencia media {lat}")
    _with_db(run)


def cmd_export(args):
    _with_db(lambda sv: print(sv.db.export(args.format)))


def cmd_wipe(args):
    from alertasilente.cli_config import ask_yes_no
    from alertasilente.privacy import wipe_all
    if not ask_yes_no("Esto borra historial, sonidos propios y ajustes. ¿Continuar?", False):
        print("No se borró nada.")
        return
    print("Borrado:", _with_db(wipe_all))


def cmd_sus(args):
    from alertasilente.evaluation import sus_score
    print(f"Puntaje SUS: {sus_score([int(a) for a in args.answers]):.1f} / 100 (>68 = por encima del promedio)")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="AlertaSilente AI")
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("gui", help="abrir la interfaz gráfica")
    g.add_argument("--simulate", action="store_true", help="alertas simuladas, sin micrófono")
    g.add_argument("--port", type=int, default=8767, help="puerto local de la ventana (solo 127.0.0.1)")
    g.add_argument("--clasica", action="store_true", help="abrir las pantallas Qt anteriores (respaldo)")
    g.set_defaults(fn=cmd_gui)

    w = sub.add_parser("web", help="servir la app para usarla desde el celular")
    w.add_argument("--lan", action="store_true", help="aceptar conexiones de otros dispositivos de la red")
    w.add_argument("--port", type=int, default=8443)
    w.add_argument("--http", action="store_true", help="sin HTTPS (el micrófono del celular lo exige; solo para pruebas)")
    w.set_defaults(fn=cmd_web)

    c = sub.add_parser("cuenta", help="crear, comprobar, listar o borrar cuentas (con dictado opcional)")
    c.add_argument("accion", choices=["crear", "entrar", "listar", "borrar"])
    c.add_argument("--usuario")
    c.add_argument("--dictado", action="store_true", help="dictar usuario y contraseña con el micrófono")
    c.set_defaults(fn=cmd_cuenta)

    m = sub.add_parser("monitor", help="escuchar el micrófono, un archivo o una demo")
    m.add_argument("--file")
    m.add_argument("--demo", action="store_true")
    m.set_defaults(fn=cmd_monitor)

    d = sub.add_parser("demo-algoritmos", help="demostración reproducible de los algoritmos A1-A10")
    d.add_argument("--algoritmo", default="todos", help="A1..A10 o 'todos'")
    d.set_defaults(fn=cmd_demo)

    sub.add_parser("config", help="configuración interactiva").set_defaults(fn=cmd_config)
    d = sub.add_parser("doctor", help="diagnóstico del entorno")
    d.add_argument("--mic", action="store_true", help="además, graba 2 s (en memoria) para probar el micrófono de verdad")
    d.set_defaults(fn=cmd_doctor)

    t = sub.add_parser("train-custom", help="registrar un sonido propio")
    t.add_argument("--name", required=True)
    t.add_argument("--examples", required=True)
    t.add_argument("--background", required=True)
    t.add_argument("--priority", type=int, default=2, choices=[1, 2, 3, 4])
    t.add_argument("--no-default-background", action="store_true",
                   help="no añadir los sonidos genéricos de fondo incluidos")
    t.add_argument("--consent", action="store_true",
                   help="autorizo guardar características numéricas de mis sonidos (no se guarda audio)")
    t.set_defaults(fn=cmd_train)

    e = sub.add_parser("evaluate", help="evaluar el sistema con ESC-50")
    e.add_argument("--esc50", required=True)
    e.add_argument("--max-per-class", type=int, default=None)
    e.add_argument("--out")
    e.add_argument("--no-confirm", action="store_true", help="solo umbral, sin confirmación de ventanas")
    e.add_argument("--split", choices=["dev", "test", "all"], default="test",
                   help="folds 1-3 = desarrollo, 4-5 = prueba (por defecto, prueba)")
    e.set_defaults(fn=cmd_evaluate)

    r = sub.add_parser("transcribe", help="transcribir un archivo con Whisper")
    r.add_argument("--file", required=True)
    r.add_argument("--model", default="base")
    r.set_defaults(fn=cmd_transcribe)

    w = sub.add_parser("wer", help="tasa de error de palabras entre dos frases")
    w.add_argument("reference")
    w.add_argument("hypothesis")
    w.set_defaults(fn=cmd_wer)

    h = sub.add_parser("history", help="buscar en el historial de alertas")
    h.add_argument("--text")
    h.add_argument("--min-priority", type=int, default=0, choices=[0, 1, 2, 3, 4])
    h.add_argument("--limit", type=int, default=20)
    h.set_defaults(fn=cmd_history)

    sub.add_parser("stats", help="estadísticas del historial").set_defaults(fn=cmd_stats)
    x = sub.add_parser("export", help="exportar el historial")
    x.add_argument("--format", choices=["csv", "json"], default="csv")
    x.set_defaults(fn=cmd_export)
    sub.add_parser("wipe", help="borrar todos los datos de la persona").set_defaults(fn=cmd_wipe)

    s = sub.add_parser("sus", help="calcular el puntaje SUS de usabilidad")
    s.add_argument("answers", nargs=10)
    s.set_defaults(fn=cmd_sus)
    return p


def main(argv=None):
    if argv is None and len(sys.argv) == 1 and getattr(sys, "frozen", False):
        argv = ["gui"]                 # doble clic en el .exe: abrir la interfaz
    args = build_parser().parse_args(argv)
    from alertasilente.logging_setup import setup_logging
    setup_logging()
    try:
        return args.fn(args) or 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # mensaje claro en lugar de un traceback largo
        import logging
        logging.getLogger("alertasilente").exception("Error en el comando %s", args.cmd)
        print(f"\nError: {exc}\nSi es un problema de modelos/internet, ejecuta: python scripts/precache_models.py")
        return 1


if __name__ == "__main__":
    sys.exit(main())
