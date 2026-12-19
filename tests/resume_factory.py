"""Builds tiny resume files for tests: a PDF written by hand, and a DOCX zipped by hand."""
import zipfile

from pypdf import PdfWriter

from bookpractice import config

WORD_NS = config.WORD_NAMESPACE
MC_NS = config.MARKUP_COMPATIBILITY_NAMESPACE


def _pdf_escape(text):
    """Escape the characters that are special inside a PDF string."""
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_text_pdf(path, lines):
    """Write a one-page PDF that shows each line of text on its own row, with a correct cross-reference table."""
    rows = "".join(f"BT /F1 12 Tf 50 {750 - 20 * index} Td ({_pdf_escape(line)}) Tj ET\n"
                   for index, line in enumerate(lines))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(rows)} >>\nstream\n{rows}endstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    body = "%PDF-1.4\n"
    offsets = []
    for number, content in enumerate(objects, start=1):
        offsets.append(len(body))
        body += f"{number} 0 obj\n{content}\nendobj\n"
    xref_at = len(body)
    body += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    body += "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    body += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n"
    path.write_bytes(body.encode("latin-1"))
    return path


def write_blank_pdf(path):
    """Write a one-page PDF with no text, like a scanned page."""
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    with open(path, "wb") as handle:
        writer.write(handle)
    return path


def docx_document_xml(paragraphs_xml):
    """A word/document.xml holding the given paragraph XML."""
    return (f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{WORD_NS}" xmlns:mc="{MC_NS}">'
            f"<w:body>{paragraphs_xml}</w:body></w:document>")


def paragraph(*runs):
    """One w:p holding the given inner XML pieces (see text_run, TAB and BREAK)."""
    return "<w:p>" + "".join(runs) + "</w:p>"


def text_run(text):
    """A w:r holding one w:t."""
    return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'


TAB = "<w:r><w:tab/></w:r>"
NO_BREAK_HYPHEN = "<w:r><w:noBreakHyphen/></w:r>"
SOFT_HYPHEN = "<w:r><w:softHyphen/></w:r>"
BREAK = "<w:r><w:br/></w:r>"


def write_docx(path, paragraphs_xml, member=config.DOCX_BODY_PATH):
    """Write a DOCX (a zip) whose body part holds the given paragraphs, compressed as Word does."""
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr(member, docx_document_xml(paragraphs_xml))
    return path
