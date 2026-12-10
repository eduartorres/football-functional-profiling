"""
Calcula las páginas del índice, la lista de tablas y la lista de figuras, y reconstruye el documento.

Primera pasada: build.py --mark genera el documento con las entradas del índice marcadas; LibreOffice lo
convierte a PDF y se busca en qué página empieza cada título y cada leyenda del cuerpo. Segunda pasada:
build.py usa esas páginas (toc_pages.json) como valores en caché de los campos. Word vuelve a calcular
los índices al abrir el documento. Requiere LibreOffice (soffice) y pdfplumber.

Uso: python reports/documento/build/build_toc.py
"""

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pdfplumber

HERE = Path(__file__).resolve().parent
DOCX = HERE.parent / "Perfilamiento funcional de jugadores.docx"


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip()


def run(*args):
    subprocess.run([sys.executable, str(HERE / "build.py"), *args], check=True, capture_output=True)


def main() -> None:
    (HERE / "toc_pages.json").unlink(missing_ok=True)
    run("--mark")
    sys.path.insert(0, str(HERE))
    from content import C  # noqa: E402

    heads = [v for k, v in C if k in ("h1", "h2")]
    caps = [v["caption"] for k, v in C if k == "table" and re.match(r"Tabla \d", v["caption"])]
    caps += [v["caption"] for k, v in C if k == "image"]
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            ["soffice", "--headless", "--convert-to", "pdf", "--outdir", tmp, str(DOCX)],
            check=True,
            capture_output=True,
        )
        pdf = Path(tmp) / (DOCX.stem + ".pdf")
        with pdfplumber.open(pdf) as doc:
            pages = [[norm(x) for x in (pg.extract_text() or "").split("\n")] for pg in doc.pages]
    found = {}
    for text in heads + caps:
        key = norm(text)[:40]
        for i, lines in enumerate(pages, 1):
            # las entradas del índice llevan la marca §; el cuerpo no
            if any(ln.startswith(key) for ln in lines):
                found[text] = i
                break
    # las leyendas se guardan con el texto que muestra el índice: «Tabla N. título»
    out = {}
    for text, page in found.items():
        out[norm(text)] = page
    (HERE / "toc_pages.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    missing = [t for t in heads + caps if t not in found]
    run()
    print("páginas:", len(found), "sin ubicar:", missing)


if __name__ == "__main__":
    main()
