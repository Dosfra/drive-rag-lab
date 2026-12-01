"""Turn downloaded files into clean Markdown text.

Every format ends up as the same thing: headings ('#', '##'), bullet lines ('- ') and
pipe tables ('| a | b |'). Keeping headings lets the chunker split on sections; keeping
tables as pipe rows keeps each value next to its column name.
"""

import contextlib
import io
import re

import pymupdf
import pymupdf4llm
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from openpyxl import load_workbook

GOOGLE_DOC = "application/vnd.google-apps.document"
GOOGLE_SHEET = "application/vnd.google-apps.spreadsheet"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PDF = "application/pdf"


def pipe_table(rows: list[list[str]]) -> str:
    rows = [[str(c).replace("|", "/").replace("\n", " ").strip() for c in r] for r in rows if any(str(c).strip() for c in r)]
    if not rows:
        return ""
    lines = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * len(rows[0])]
    lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(lines)


def parse_docx(data: bytes) -> str:
    """Walk the Word document in order, so tables stay where they were in the text."""
    doc = Document(io.BytesIO(data))
    out = []
    for el in doc.element.body.iterchildren():
        if el.tag.endswith("}p"):
            p = Paragraph(el, doc)
            text, style = p.text.strip(), (p.style.name if p.style is not None else "")
            if not text:
                continue
            if style == "Title":
                out.append(f"# {text}")
            elif style.startswith("Heading"):
                level = int(style.split()[-1]) if style.split()[-1].isdigit() else 1
                out.append(f"{'#' * level} {text}")
            elif style.startswith("List"):
                out.append(f"- {text}")
            else:
                out.append(text)
        elif el.tag.endswith("}tbl"):
            table = Table(el, doc)
            out.append(pipe_table([[cell.text for cell in row.cells] for row in table.rows]))
    return "\n\n".join(out)


def parse_xlsx(data: bytes) -> str:
    """Every sheet becomes a section ('## Sheet name') with its rows as a pipe table."""
    wb = load_workbook(io.BytesIO(data), data_only=True)
    out = []
    for ws in wb.worksheets:
        rows = [[_cell(v) for v in row] for row in ws.iter_rows(values_only=True)]
        if rows:
            out.append(f"## {ws.title}\n\n{pipe_table(rows)}")
    return "\n\n".join(out)


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def parse_pdf(data: bytes) -> str:
    """pymupdf4llm rebuilds headings and tables from the PDF layout."""
    with contextlib.redirect_stdout(io.StringIO()):  # hide its OCR advice messages
        return pymupdf4llm.to_markdown(pymupdf.open(stream=data, filetype="pdf"))


def clean(text: str) -> str:
    text = re.sub(r"\\([-+|*_#.()\[\]!>`])", r"\1", text)  # Google's Markdown escapes: \- \+ \|
    text = text.replace("**", "").replace("<br>", " ")
    text = re.sub(r"^\|(\s*:?-+:?\s*\|)+\s*$", lambda m: "|" + "---|" * (m.group(0).count("|") - 1), text, flags=re.M)  # "| :---- |" -> "|---|"
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def parse(data: bytes, mime_type: str) -> str:
    """Bytes as downloaded (Google files already exported) -> clean Markdown."""
    if mime_type == GOOGLE_DOC:
        text = data.decode("utf-8")
    elif mime_type in (GOOGLE_SHEET, XLSX):
        text = parse_xlsx(data)
    elif mime_type == DOCX:
        text = parse_docx(data)
    elif mime_type == PDF:
        text = parse_pdf(data)
    else:
        raise ValueError(f"Unsupported file type: {mime_type}")
    return clean(text)


STOPWORDS = {
    "fr": {"le", "la", "les", "de", "des", "est", "et", "en", "une", "du", "pour", "dans", "sont", "par", "au", "avec",
           "que", "qui", "quel", "quelle", "ont", "il", "je", "ce", "pas", "sur", "faut", "combien", "comment"},
    "en": {"the", "and", "of", "to", "is", "in", "for", "are", "with", "be", "on", "at", "must", "each"},
    "nl": {"de", "het", "een", "en", "van", "is", "op", "met", "voor", "zijn", "bij", "wordt", "worden", "elke"},
    "de": {"der", "die", "das", "und", "ist", "nicht", "mit", "für", "auf", "ein", "eine", "wie", "wann", "wer",
           "werden", "muss", "bei", "zu", "den", "dem", "welche"},
    "es": {"el", "la", "los", "las", "de", "del", "y", "es", "en", "un", "una", "para", "por", "con", "que", "qué",
           "cuál", "cuándo", "cómo", "se", "debe", "son"},
    "it": {"il", "lo", "la", "gli", "le", "di", "del", "della", "e", "è", "un", "una", "per", "con", "che", "come",
           "quando", "quale", "sono", "deve", "non"},
    "pt": {"o", "a", "os", "as", "de", "do", "da", "e", "é", "em", "um", "uma", "para", "por", "com", "que", "não",
           "quando", "como", "qual", "são", "deve"},
}


def detect_language(text: str) -> str:
    """Pick, among the company's languages, the one whose common small words appear most often.
    Ties go to the company's main language."""
    from src.company import profile
    candidates = [profile()["main_language"]] + [l for l in profile()["languages"] if l != profile()["main_language"]]
    words = re.findall(r"[a-zà-ÿ]+", text.lower())
    scores = {lang: sum(w in STOPWORDS[lang] for w in words) for lang in candidates}
    return max(scores, key=scores.get)
