"""Conversión de archivos a Markdown (sin base de datos)."""
import io

import pytest

from app.services.file_import import FileImportError, extract_markdown


def _docx() -> bytes:
    from docx import Document
    d = Document()
    d.add_heading("Reinicio del módem", level=1)
    d.add_paragraph("Desconecta el módem durante treinta segundos y vuelve a conectarlo.")
    d.add_paragraph("Verifica que la luz de internet quede fija.", style="List Bullet")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text, t.cell(1, 0).text, t.cell(1, 1).text = "Luz", "Estado", "Verde", "OK"
    buf = io.BytesIO(); d.save(buf); return buf.getvalue()


def _pdf() -> bytes:
    # PDF mínimo válido con texto extraíble (fuente estándar Helvetica).
    stream = b"BT /F1 12 Tf 72 720 Td (Procedimiento de respaldo semanal de servidores) Tj ET"
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offsets.append(out.tell()); out.write(b"%d 0 obj\n" % i + o + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
    for off in offsets:
        out.write(b"%010d 00000 n \n" % off)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref))
    return out.getvalue()


def test_markdown_keeps_title():
    title, md = extract_markdown("guia.md", "# Cambio de contraseña\n\nEntra al portal y elige Cambiar.".encode())
    assert title == "Cambio de contraseña" and md.startswith("# Cambio")


def test_txt_latin1_gets_title_from_filename():
    title, md = extract_markdown("politica_de_uso.txt", "Uso aceptable del equipo de cómputo institucional.".encode("cp1252"))
    assert title == "politica de uso" and md.startswith("# politica de uso") and "cómputo" in md


def test_docx_headings_lists_tables():
    title, md = extract_markdown("modem.docx", _docx())
    assert title == "Reinicio del módem"
    assert "## Reinicio del módem" in md and "- Verifica" in md and "| Luz | Estado |" in md


def test_pdf_text():
    title, md = extract_markdown("respaldo.pdf", _pdf())
    assert "respaldo semanal" in md and title == "respaldo"


@pytest.mark.parametrize("name,data,msg", [
    ("virus.exe", b"MZ....", "Allowed formats"),
    ("vacio.txt", b"", "empty"),
    ("corto.md", b"hola", "too little"),
    ("roto.pdf", b"%PDF-1.4 basura", "PDF"),
    ("roto.docx", b"no es zip", "Word"),
])
def test_rejects_bad_files(name, data, msg):
    with pytest.raises(FileImportError, match=msg):
        extract_markdown(name, data)
