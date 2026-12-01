"""Build the fictional NordFroid corpus: corpus_src/*.md -> corpus/<Folder>/<file>.<docx|pdf|xlsx>.

Each source file starts with a small header:
    ---
    file: PRO-014_Gestion_des_alertes_entrepot
    folder: Operations
    format: docx            # docx | pdf | xlsx
    language: fr
    ---
followed by simple Markdown: '#', '##', '###' headings, '- ' bullets, '1. ' numbered
items, pipe tables and plain paragraphs. For xlsx, each '## Sheet name' starts a sheet
and the pipe table under it becomes that sheet's rows.
"""

import shutil
from pathlib import Path

from docx import Document
from openpyxl import Workbook
from openpyxl.styles import Font
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parent.parent
SRC, OUT = ROOT / "corpus_src", ROOT / "corpus"


def read_source(path: Path) -> tuple[dict, list[str]]:
    text = path.read_text(encoding="utf-8")
    _, header, body = text.split("---", 2)
    meta = dict(line.split(":", 1) for line in header.strip().splitlines())
    return {k.strip(): v.strip() for k, v in meta.items()}, body.strip().splitlines()


def blocks(lines: list[str]):
    """Yield (kind, payload): heading, bullet, number, table, para."""
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if not line.strip():
            i += 1
            continue
        if line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(set(c) <= set("-: ") for c in cells):  # skip the |---| separator
                    rows.append(cells)
                i += 1
            yield "table", rows
            continue
        if line.startswith("#"):
            level = len(line) - len(line.lstrip("#"))
            yield "heading", (level, line.lstrip("#").strip())
        elif line.startswith("- "):
            yield "bullet", line[2:]
        elif line[:3].rstrip(". ").isdigit() and ". " in line[:4]:
            yield "number", line.split(". ", 1)[1]
        else:
            yield "para", line
        i += 1


def build_docx(meta, lines, out: Path):
    doc = Document()
    doc.core_properties.title = meta.get("title", out.stem)
    for kind, payload in blocks(lines):
        if kind == "heading":
            level, text = payload
            doc.add_heading(text, level=level)
        elif kind == "bullet":
            doc.add_paragraph(payload, style="List Bullet")
        elif kind == "number":
            doc.add_paragraph(payload, style="List Number")
        elif kind == "table":
            table = doc.add_table(rows=len(payload), cols=len(payload[0]))
            table.style = "Table Grid"
            for r, row in enumerate(payload):
                for c, cell in enumerate(row):
                    table.cell(r, c).text = cell
                    if r == 0:
                        for run in table.cell(r, c).paragraphs[0].runs:
                            run.bold = True
            doc.add_paragraph()
        else:
            doc.add_paragraph(payload)
    doc.save(out)


def build_pdf(meta, lines, out: Path):
    styles = getSampleStyleSheet()
    heading_style = {1: styles["Title"], 2: styles["Heading2"], 3: styles["Heading3"]}
    story, pending = [], []

    def flush_list():
        if pending:
            story.append(ListFlowable([ListItem(Paragraph(t, styles["BodyText"])) for t in pending], bulletType="bullet"))
            pending.clear()

    for kind, payload in blocks(lines):
        if kind in ("bullet", "number"):
            pending.append(payload)
            continue
        flush_list()
        if kind == "heading":
            level, text = payload
            story.append(Paragraph(text, heading_style[min(level, 3)]))
        elif kind == "table":
            data = [[Paragraph(c, styles["BodyText"]) for c in row] for row in payload]
            t = Table(data, repeatRows=1, hAlign="LEFT")
            t.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DDE7F0")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            story += [t, Spacer(1, 0.4 * cm)]
        else:
            story.append(Paragraph(payload, styles["BodyText"]))
    flush_list()
    SimpleDocTemplate(str(out), pagesize=A4, title=meta.get("title", out.stem),
                      leftMargin=2 * cm, rightMargin=2 * cm).build(story)


def build_xlsx(meta, lines, out: Path):
    wb = Workbook()
    wb.remove(wb.active)
    sheet = None
    for kind, payload in blocks(lines):
        if kind == "heading" and payload[0] == 2:
            sheet = wb.create_sheet(payload[1][:31])
        elif kind == "table" and sheet is not None:
            for r, row in enumerate(payload, start=1):
                for c, cell in enumerate(row, start=1):
                    value = float(cell) if cell.replace(".", "", 1).isdigit() else cell
                    sheet.cell(r, c, value).font = Font(bold=(r == 1))
            for col in sheet.columns:
                sheet.column_dimensions[col[0].column_letter].width = max(len(str(c.value or "")) for c in col) + 2
    wb.save(out)


BUILDERS = {"docx": build_docx, "pdf": build_pdf, "xlsx": build_xlsx}

if __name__ == "__main__":
    shutil.rmtree(OUT, ignore_errors=True)
    counts = {}
    for src in sorted(SRC.glob("*.md")):
        meta, lines = read_source(src)
        folder = OUT / meta["folder"]
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / f"{meta['file']}.{meta['format']}"
        BUILDERS[meta["format"]](meta, lines, out)
        key = (meta["folder"], meta["language"], meta["format"])
        counts[key] = counts.get(key, 0) + 1
    total = sum(counts.values())
    print(f"Built {total} documents into corpus/")
    for (folder, lang, fmt), n in sorted(counts.items()):
        print(f"  {folder:<11} {lang}  {fmt:<4} x{n}")
