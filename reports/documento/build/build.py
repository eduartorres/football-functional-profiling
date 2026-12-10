"""
Construye el documento del trabajo de grado a partir de content.py.

Reutiliza el tamaño de página y los estilos de plantilla.docx, ajusta la tipografía y el espaciado
para una composición compacta y reemplaza todo su contenido. La salida tiene siempre el mismo nombre.
Uso: python reports/documento/build/build.py
"""

import json
import re
import sys
from pathlib import Path

import docx
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Emu, Inches, Pt, RGBColor, Twips

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from content import TITLE, C  # noqa: E402

doc = docx.Document(str(HERE / "plantilla.docx"))
body = doc.element.body
final_sectpr = body.sectPr
for el in list(body):
    if el is not final_sectpr:
        body.remove(el)

SERIF = "Times New Roman"


def set_font(style, size=None, bold=None, italic=None):
    # fuente explícita, sin depender del tema de la plantilla
    style.font.name = SERIF
    rpr = style.element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.append(fonts)
    for k in list(fonts.attrib):
        del fonts.attrib[k]
    for k in ("ascii", "hAnsi", "cs", "eastAsia"):
        fonts.set(qn(f"w:{k}"), SERIF)
    style.font.color.rgb = RGBColor(0, 0, 0)
    if size:
        style.font.size = Pt(size)
    if bold is not None:
        style.font.bold = bold
    if italic is not None:
        style.font.italic = italic


def spacing(style, before, after, line=None, keep=None):
    pf = style.paragraph_format
    pf.space_before, pf.space_after = Pt(before), Pt(after)
    if line:
        pf.line_spacing = line
    if keep is not None:
        pf.keep_with_next = keep


# composición sobria y compacta: texto justificado a 11 pt, interlineado 1,1 y títulos en la misma familia
ST = doc.styles
set_font(ST["Normal"], 11)
spacing(ST["Normal"], 0, 5, 1.15)
ST["Normal"].paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
ST["Normal"].paragraph_format.widow_control = True
set_font(ST["Title"], 17, bold=True)
spacing(ST["Title"], 0, 6, 1.0)
ST["Title"].paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
set_font(ST["Heading 1"], 14.5, bold=True)
spacing(ST["Heading 1"], 14, 5, 1.0, keep=True)
set_font(ST["Heading 2"], 12, bold=True)
spacing(ST["Heading 2"], 9, 3, 1.0, keep=True)
set_font(ST["Heading 3"], 11, bold=True, italic=False)
spacing(ST["Heading 3"], 6, 2, 1.0, keep=True)
set_font(ST["List Bullet"], 11)
spacing(ST["List Bullet"], 0, 2, 1.15)

# índices: títulos, tablas y figuras en orden de aparición, para la tabla de contenido y las listas
HEADS, TABLES, FIGURES = [], [], []
# páginas de cada entrada, calculadas al renderizar el documento (build_toc.py); sin ellas se deja 0
PAGES_FILE = HERE / "toc_pages.json"
PAGES = json.loads(PAGES_FILE.read_text(encoding="utf-8")) if PAGES_FILE.exists() else {}
MARK = (
    "--mark" in sys.argv
)  # primera pasada: marca las entradas del índice para no confundirlas con el cuerpo


def fld(par, instr, cached="", bold=None):
    """Campo de Word (SEQ, TOC) con su resultado en caché, para que se vea aunque no se actualice."""

    def r(tag, **attrs):
        run = OxmlElement("w:r")
        if bold:
            rpr = OxmlElement("w:rPr")
            rpr.append(OxmlElement("w:b"))
            run.append(rpr)
        el = OxmlElement(tag)
        for k, v in attrs.items():
            el.set(qn(k), v)
        run.append(el)
        par._p.append(run)
        return el

    r("w:fldChar", **{"w:fldCharType": "begin"})
    it = r("w:instrText", **{"xml:space": "preserve"})
    it.text = f" {instr} "
    r("w:fldChar", **{"w:fldCharType": "separate"})
    if cached:
        t = r("w:t", **{"xml:space": "preserve"})
        t.text = cached
    r("w:fldChar", **{"w:fldCharType": "end"})


def caption(par, label, number, title, store):
    """Leyenda numerada con un campo SEQ, para que Word pueda armar la lista de tablas o de figuras."""
    r = par.add_run(f"{label} ")
    r.bold = True
    fld(par, f"SEQ {label} \\* ARABIC", str(number), bold=True)
    r = par.add_run(". ")
    r.bold = True
    r = par.add_run(title)
    r.italic = True
    store.append(f"{label} {number}. {title}")


TOKEN = re.compile(r"(\*\*.+?\*\*|\*.+?\*)")


def add_runs(par, text, size=None):
    for part in TOKEN.split(text):
        if not part:
            continue
        if part.startswith("**"):
            r = par.add_run(part[2:-2])
            r.bold = True
        elif part.startswith("*"):
            r = par.add_run(part[1:-1])
            r.italic = True
        else:
            r = par.add_run(part)
        if size:
            r.font.size = Pt(size)
    return par


def para(text, style="Normal", align=None, size=None):
    par = doc.add_paragraph(style=style)
    add_runs(par, text, size)
    if align is not None:
        par.alignment = align
    return par


# numeración simple para objetivos (sin depender de definiciones de numeración del original)
def numbered(items, prefix="OE"):
    # objetivos (OE1, OE2...) o listas numeradas simples (1, 2...), con sangría francesa
    for i, t in enumerate(items, 1):
        par = doc.add_paragraph(style="Normal")
        par.paragraph_format.left_indent = Emu(274320)
        par.paragraph_format.first_line_indent = Emu(-274320)
        add_runs(par, f"{prefix}{i}.\t{t}")


def set_cell_border(cell, **kw):
    tcPr = cell._tc.get_or_add_tcPr()
    borders = tcPr.find(qn("w:tcBorders"))
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tcPr.append(borders)
    for edge, val in kw.items():
        el = OxmlElement(f"w:{edge}")
        for k, v in val.items():
            el.set(qn(f"w:{k}"), str(v))
        borders.append(el)


def set_landscape(section, landscape):
    w, h = section.page_width, section.page_height
    if landscape and w < h or (not landscape and w > h):
        section.page_width, section.page_height = h, w
    section.orientation = WD_ORIENT.LANDSCAPE if landscape else WD_ORIENT.PORTRAIT


def add_table(spec):
    if spec["landscape"]:
        sec = doc.add_section(WD_SECTION.NEW_PAGE)
        set_landscape(sec, True)
    cap = doc.add_paragraph(style="Normal")
    m = re.match(r"Tabla ([A-Z]?)(\d+)\.\s*(.*)", spec["caption"])
    if m.group(1):
        # tablas de anexos (A1, D1): numeración propia, fuera de la lista de tablas
        r = cap.add_run(f"Tabla {m.group(1)}{m.group(2)}. ")
        r.bold = True
        r = cap.add_run(m.group(3))
        r.italic = True
    else:
        caption(cap, "Tabla", int(m.group(2)), m.group(3), TABLES)
    cap.paragraph_format.keep_with_next = True
    cap.paragraph_format.space_before = Pt(6)
    cap.paragraph_format.space_after = Pt(3)
    headers, rows, widths, fs = spec["headers"], spec["rows"], spec["widths"], spec["font"]
    t = doc.add_table(rows=1 + len(rows), cols=len(headers))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    # bordes horizontales tipo APA: superior, bajo encabezado e inferior; líneas finas entre filas
    tblPr = t._tbl.tblPr
    lay = OxmlElement("w:tblLayout")
    lay.set(qn("w:type"), "fixed")
    tblPr.append(lay)
    for i, row in enumerate([headers] + rows):
        for j, val in enumerate(row):
            cell = t.cell(i, j)
            cell.width = Twips(widths[j])
            cp = cell.paragraphs[0]
            cp.paragraph_format.space_after = Pt(1)
            cp.paragraph_format.space_before = Pt(1)
            cp.paragraph_format.line_spacing = 1.0
            cp.alignment = WD_ALIGN_PARAGRAPH.LEFT
            # tablas cortas en una sola página: cada fila se mantiene con la siguiente
            if len(rows) <= 12 and i < len(rows):
                cp.paragraph_format.keep_with_next = True
            run = cp.add_run(str(val))
            run.font.size = Pt(fs)
            if i == 0:
                run.bold = True
            b = {}
            if i == 0:
                b["top"] = {"val": "single", "sz": 8, "color": "000000"}
                b["bottom"] = {"val": "single", "sz": 6, "color": "000000"}
            elif i == len(rows):
                b["bottom"] = {"val": "single", "sz": 8, "color": "000000"}
            else:
                b["bottom"] = {"val": "single", "sz": 2, "color": "BFBFBF"}
            set_cell_border(cell, **b)
        cs = OxmlElement("w:cantSplit")
        t.rows[i]._tr.get_or_add_trPr().append(cs)
        if i == 0:
            trPr = t.rows[0]._tr.get_or_add_trPr()
            h = OxmlElement("w:tblHeader")
            h.set(qn("w:val"), "true")
            trPr.append(h)
    # anchos de columna en la grilla
    grid = t._tbl.tblGrid
    for j, gc in enumerate(grid.findall(qn("w:gridCol"))):
        gc.set(qn("w:w"), str(widths[j]))
    if spec.get("note"):
        n = doc.add_paragraph(style="Normal")
        n.paragraph_format.space_before = Pt(2)
        n.paragraph_format.space_after = Pt(8)
        r = n.add_run("Nota. ")
        r.italic = True
        r.font.size = Pt(9)
        r = n.add_run(spec["note"])
        r.font.size = Pt(9)
    else:
        gap = doc.add_paragraph(style="Normal")
        gap.paragraph_format.space_after = Pt(0)
        gap.paragraph_format.line_spacing = 0.6
    if spec["landscape"]:
        sec = doc.add_section(WD_SECTION.NEW_PAGE)
        set_landscape(sec, False)


# portada
doc.add_paragraph(TITLE, style="Title")
for kind, val in C:
    if kind == "subtitle":
        para(val, align=WD_ALIGN_PARAGRAPH.CENTER).paragraph_format.space_after = Pt(10)
    elif kind == "meta":
        mp = para(val, align=WD_ALIGN_PARAGRAPH.CENTER)
        mp.paragraph_format.space_after = Pt(1)
    elif kind == "h1":
        doc.add_paragraph(val, style="Heading 1")
        HEADS.append((1, val))
    elif kind == "h2":
        doc.add_paragraph(val, style="Heading 2")
        HEADS.append((2, val))
    elif kind == "h3":
        doc.add_paragraph(val, style="Heading 3")
    elif kind == "p":
        para(val)
    elif kind == "bullets":
        for it in val:
            para(it, style="List Bullet")
    elif kind == "numbered":
        numbered(val)
    elif kind == "numbered_plain":
        numbered(val, prefix="")
    elif kind == "table":
        add_table(val)
    elif kind == "ref":
        par = para(val, align=WD_ALIGN_PARAGRAPH.LEFT)
        par.paragraph_format.space_after = Pt(3)
        par.paragraph_format.left_indent = Emu(274320)
        par.paragraph_format.first_line_indent = Emu(-274320)
    elif kind == "image":
        img = HERE.parents[2] / val["path"]
        ip = doc.add_paragraph(style="Normal")
        ip.alignment = WD_ALIGN_PARAGRAPH.CENTER
        ip.paragraph_format.keep_with_next = True
        ip.add_run().add_picture(str(img), width=Inches(val.get("width", 6.5)))
        cap = doc.add_paragraph(style="Normal")
        cap.paragraph_format.space_after = Pt(8)
        m = re.match(r"Figura (\d+)\.\s*(.*)", val["caption"])
        caption(cap, "Figura", int(m.group(1)), m.group(2), FIGURES)
    elif kind == "pagebreak":
        doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    elif kind == "toc":
        toc_anchor = doc.add_paragraph()


def index_block(anchor, title, instr, entries):
    """Título y entradas de un índice, insertados antes del ancla; cada entrada lleva su página en caché."""
    width = Inches(8.5) - final_sectpr_margins()
    t = doc.add_paragraph(title, style="TOC Heading")
    set_font(t.style, 14.5, bold=True)
    anchor._p.addprevious(t._p)
    for i, (level, text) in enumerate(entries):
        par = doc.add_paragraph(style="Normal")
        par.alignment = WD_ALIGN_PARAGRAPH.LEFT
        pf = par.paragraph_format
        pf.space_after = Pt(2)
        pf.left_indent = Inches(0.3 * (level - 1))
        pf.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        if i == 0:
            # el campo abarca todas las entradas: Word lo regenera al abrir el documento
            begin = OxmlElement("w:r")
            fc = OxmlElement("w:fldChar")
            fc.set(qn("w:fldCharType"), "begin")
            begin.append(fc)
            par._p.append(begin)
            ir = OxmlElement("w:r")
            it = OxmlElement("w:instrText")
            it.set(qn("xml:space"), "preserve")
            it.text = f" {instr} "
            ir.append(it)
            par._p.append(ir)
            sep = OxmlElement("w:r")
            fc = OxmlElement("w:fldChar")
            fc.set(qn("w:fldCharType"), "separate")
            sep.append(fc)
            par._p.append(sep)
        run = par.add_run(("§" if MARK else "") + text)
        run.bold = level == 1 and instr.startswith("TOC \\o")
        par.add_run("\t" + str(PAGES.get(text, 0)))
        if i == len(entries) - 1:
            end = OxmlElement("w:r")
            fc = OxmlElement("w:fldChar")
            fc.set(qn("w:fldCharType"), "end")
            end.append(fc)
            par._p.append(end)
        anchor._p.addprevious(par._p)
    gap = doc.add_paragraph()
    anchor._p.addprevious(gap._p)


def final_sectpr_margins():
    sec = doc.sections[0]
    return sec.left_margin + sec.right_margin


index_block(toc_anchor, "Contenido", 'TOC \\o "1-2" \\h \\z \\u', HEADS)
index_block(toc_anchor, "Lista de tablas", 'TOC \\h \\z \\c "Tabla"', [(1, x) for x in TABLES])
index_block(toc_anchor, "Lista de figuras", 'TOC \\h \\z \\c "Figura"', [(1, x) for x in FIGURES])
toc_anchor._p.getparent().remove(toc_anchor._p)
# Word actualiza campos (índices y numeración) al abrir el documento
upd = OxmlElement("w:updateFields")
upd.set(qn("w:val"), "true")
doc.settings.element.append(upd)

# nombre fijo: cada reconstrucción reemplaza el mismo archivo
out = str(HERE.parent / "Perfilamiento funcional de jugadores.docx")
props = doc.core_properties
props.author = props.last_modified_by = "Eduar Felipe Riaño Torres"
props.comments = ""
doc.save(out)
print("ok", out)
