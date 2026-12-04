"""Genera docs/ALGORITMOS.md: une el contenido descriptivo (scripts/algorithms_content.py) con
 - el código fuente REAL extraído con `ast` (no copiado a mano),
 - la salida REAL de `python backend/main.py demo-algoritmos --algoritmo Ax`,
 - el resultado REAL de pytest del archivo de pruebas de cada algoritmo,
 - diagramas de flujo dibujados con Graphviz (docs/img/flujo_Ax.png).
Uso: python scripts/build_algorithm_docs.py"""
from __future__ import annotations
import ast, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from algorithms_content import ALGORITHMS  # noqa: E402

IMG = ROOT / "docs" / "img"
IMG.mkdir(parents=True, exist_ok=True)


def extract(path: str, qualname: str) -> tuple[str, int, int]:
    src = (ROOT / path).read_text(encoding="utf-8")
    tree, lines = ast.parse(src), src.splitlines()
    parts = qualname.split(".")
    nodes = tree.body
    node = None
    for p in parts:
        node = next((n for n in nodes if getattr(n, "name", None) == p), None)
        if node is None:
            raise KeyError(f"{qualname} no está en {path}")
        nodes = getattr(node, "body", [])
    start = (node.decorator_list[0].lineno if node.decorator_list else node.lineno)
    return "\n".join(lines[start - 1:node.end_lineno]), start, node.end_lineno


def run(cmd: list[str]) -> str:
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=900)
    return (r.stdout + r.stderr).strip()


def main() -> None:
    out = ["# Algoritmos desarrollados · AlertaSilente AI\n",
           "Cada algoritmo se documenta con los 20 puntos pedidos. El **código fuente**, la **salida de la demostración** y el **resultado de las pruebas** "
           "de este documento los genera `scripts/build_algorithm_docs.py` ejecutando el proyecto real (no están escritos a mano).\n",
           "Para reproducir todo:\n\n```bash\npython backend/main.py demo-algoritmos --algoritmo todos      # demostración sin hardware\n"
           "python -m pytest tests/test_a1_audio_validation.py -v   # (A1..A10, uno por algoritmo)\n```\n",
           "## Índice\n"]
    out += [f"- [{a['nombre']}](#{k.lower()})" for k, a in ALGORITHMS.items()]
    out.append("\n**Qué es propio y qué es una biblioteca:** son bibliotecas externas YAMNet (red neuronal preentrenada), TFLite, Whisper, SQLite, NumPy, PySide6. "
               "Es desarrollo propio todo lo descrito en A1–A10 (validación, características, agregación, umbral, consenso, prioridad, enfriamiento, clasificador de sonidos propios, segmentación, WER, búsqueda/estadísticas).\n")
    summary = []
    for k, a in ALGORITHMS.items():
        print("procesando", k)
        dot = IMG / f"flujo_{k}.dot"
        dot.write_text(a["dot"], encoding="utf-8")
        run(["dot", "-Tpng", "-Gdpi=110", str(dot), "-o", str(IMG / f"flujo_{k}.png")])
        dot.unlink()
        demo = run([sys.executable, "backend/main.py", "demo-algoritmos", "--algoritmo", k])
        t = run([sys.executable, "-m", "pytest", a["prueba_archivo"], "-q", "-p", "no:cacheprovider"])
        last = [l for l in t.splitlines() if re.search(r"\d+ passed|failed|error", l)]
        test_line = last[-1] if last else t[-200:]
        summary.append((k, a["nombre"], a["prueba_archivo"], test_line))
        out.append(f"\n---\n\n## {a['nombre']} {{#{k.lower()}}}\n")
        items = [("1. Nombre", a["nombre"]), ("2. Finalidad", a["finalidad"]), ("3. Problema que resuelve", a["problema"]),
                 ("4. Entradas", a["entradas"]), ("5. Salidas", a["salidas"]), ("6. Variables principales", a["variables"]),
                 ("7. Estructuras de datos", a["estructuras"]), ("8. Operadores y condicionales", a["operadores"]),
                 ("9. Bucles y funciones", a["bucles"])]
        for title, body in items:
            out.append(f"**{title}.** {body}\n")
        out.append(f"**10. Pseudocódigo**\n\n```text\n{a['pseudo']}\n```\n")
        out.append(f"**11. Diagrama de flujo**\n\n![Diagrama de flujo de {k}](img/flujo_{k}.png)\n")
        out.append("**12. Implementación en Python** (extraída automáticamente del código fuente)\n")
        locs = []
        for path, names in a["funcs"]:
            for n in names:
                code, s, e = extract(path, n)
                locs.append(f"`{path}` líneas {s}–{e} (`{n}`)")
                out.append(f"`{path}` · `{n}` (líneas {s}–{e})\n\n```python\n{code}\n```\n")
        out.append("**13. Ruta / archivo exacto.** " + "; ".join(locs) + ".\n")
        out.append(f"**14. Explicación.** {a['explicacion']}\n")
        out.append(f"**15. Complejidad.** {a['complejidad']}\n")
        out.append(f"**16. Ejemplo manual.** {a['manual']}\n")
        out.append(f"**17. Prueba automatizada.** `{a['prueba_archivo']}` — ejecutable de forma individual:\n\n"
                   f"```bash\npython -m pytest {a['prueba_archivo']} -v\npython backend/main.py demo-algoritmos --algoritmo {k}\n```\n")
        out.append(f"**18. Resultado esperado.** {a['esperado']}\n")
        out.append(f"**19. Resultado obtenido al ejecutar** (ejecutado al generar este documento)\n\nDemostración:\n\n```text\n{demo}\n```\n\nPruebas: `{test_line}`\n")
        out.append(f"**20. Limitaciones y mejoras.** {a['limites']}\n")
    out.append("\n---\n\n## Resumen de pruebas por algoritmo\n\n| Algoritmo | Archivo de pruebas | Resultado |\n|---|---|---|")
    out += [f"| {k} | `{f}` | {r} |" for k, _, f, r in summary]
    (ROOT / "docs" / "ALGORITMOS.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("escrito docs/ALGORITMOS.md")


if __name__ == "__main__":
    main()
