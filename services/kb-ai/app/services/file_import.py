"""Convierte archivos subidos (Markdown, TXT, PDF, Word) en Markdown para la base de conocimiento.

El texto extraído se guarda como un BORRADOR: la IA solo lo usa después de que un supervisor
lo autoriza (en ese momento se generan los vectores). Ningún archivo binario se guarda.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_CONTENT_CHARS = 200_000
ALLOWED = {".md", ".markdown", ".txt", ".pdf", ".docx"}


class FileImportError(ValueError):
    """Archivo no válido para la base de conocimiento."""


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise FileImportError("Could not read the text encoding")


def _tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _from_pdf(data: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise FileImportError("Encrypted PDFs are not supported")
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
    except PdfReadError as exc:
        raise FileImportError("The PDF file is damaged or unreadable") from exc
    text = "\n\n".join(p for p in pages if p)
    if len(text) < 20:
        raise FileImportError("The PDF has no extractable text (it may be a scanned image)")
    return text


def _from_docx(data: bytes) -> str:
    from docx import Document
    try:
        document = Document(io.BytesIO(data))
    except Exception as exc:  # python-docx lanza varios tipos según el daño del archivo
        raise FileImportError("The Word file is damaged or is not .docx") from exc
    lines: list[str] = []
    for para in document.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style = (para.style.name or "").lower() if para.style is not None else ""
        level = re.search(r"(heading|título|titulo)\s*(\d)", style)
        if level:
            lines.append("#" * min(int(level.group(2)) + 1, 6) + " " + text)
        elif "list" in style or "lista" in style:
            lines.append("- " + text)
        else:
            lines.append(text)
    for table in document.tables:
        rows = [[cell.text.strip().replace("|", "/") for cell in row.cells] for row in table.rows]
        if rows:
            lines.append("")
            lines.append("| " + " | ".join(rows[0]) + " |")
            lines.append("|" + " --- |" * len(rows[0]))
            lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n\n".join(lines)


def extract_markdown(filename: str, data: bytes) -> tuple[str, str]:
    """Devuelve (título sugerido, contenido en Markdown)."""
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED:
        raise FileImportError("Allowed formats: .md, .txt, .pdf, .docx")
    if not data:
        raise FileImportError("The file is empty")
    if len(data) > MAX_FILE_BYTES:
        raise FileImportError("The file exceeds 10 MB")
    if suffix == ".pdf":
        text = _from_pdf(data)
    elif suffix == ".docx":
        text = _from_docx(data)
    else:
        text = _decode(data)
    text = _tidy(text)
    if len(text) < 20:
        raise FileImportError("The file has too little text")
    if len(text) > MAX_CONTENT_CHARS:
        raise FileImportError("The file has more than 200,000 characters; split it into several documents")
    heading = re.search(r"^#{1,6}\s+(.+)$", text, flags=re.MULTILINE)
    title = heading.group(1).strip() if heading else Path(filename).stem.replace("_", " ").replace("-", " ").strip()
    if not text.lstrip().startswith("#"):
        text = f"# {title}\n\n{text}"
    return title[:300], text
