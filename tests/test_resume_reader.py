import zipfile

import pytest

from bookpractice import config, resume_reader
from bookpractice.errors import BookError
from tests.resume_factory import (BREAK, NO_BREAK_HYPHEN, SOFT_HYPHEN, TAB, paragraph, text_run, write_blank_pdf,
                                  write_docx, write_text_pdf)


def read(path):
    return resume_reader.read_resume_text(path)


# --- text files ---------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["cv.txt", "cv.md", "cv.TXT", "cv.Md"])
def test_text_and_markdown_files_are_read_as_utf8(tmp_path, name):
    path = tmp_path / name
    path.write_text("Café manager\nSecond line", encoding="utf-8")
    assert read(path) == "Café manager\nSecond line"


def test_a_byte_order_mark_is_dropped(tmp_path):
    path = tmp_path / "cv.txt"
    path.write_bytes(b"\xef\xbb\xbfHello")
    assert read(path) == "Hello"


def test_a_text_file_that_is_not_utf8_is_a_plain_error(tmp_path):
    path = tmp_path / "cv.txt"
    path.write_bytes(b"caf\xe9 bad bytes \xff")
    with pytest.raises(BookError, match="UTF-8"):
        read(path)


# --- DOCX ---------------------------------------------------------------------------------------

def test_a_docx_gives_one_line_per_paragraph(tmp_path):
    path = write_docx(tmp_path / "cv.docx", paragraph(text_run("Jane "), text_run("Doe")) + paragraph(text_run("Manager")))
    assert read(path).strip("\n").split("\n") == ["Jane Doe", "Manager"]


def test_a_docx_tab_is_a_space_and_a_break_is_a_newline(tmp_path):
    path = write_docx(tmp_path / "cv.docx", paragraph(text_run("Role"), TAB, text_run("2019"), BREAK, text_run("next")))
    assert "Role 2019\nnext" in read(path)


def test_docx_extension_is_case_insensitive(tmp_path):
    path = write_docx(tmp_path / "CV.DOCX", paragraph(text_run("Hello")))
    assert "Hello" in read(path)


def test_docx_text_in_a_table_is_read(tmp_path):
    table = "<w:tbl><w:tr><w:tc>" + paragraph(text_run("In a cell")) + "</w:tc></w:tr></w:tbl>"
    assert "In a cell" in read(write_docx(tmp_path / "cv.docx", table))


def test_text_in_a_paragraph_inside_a_paragraph_is_read_once(tmp_path):
    nested = "<w:p>" + text_run("outer") + "<w:r><w:txbxContent>" + paragraph(text_run("inner")) + "</w:txbxContent></w:r></w:p>"
    assert read(write_docx(tmp_path / "cv.docx", nested)).count("inner") == 1


def test_a_tab_stop_in_the_paragraph_properties_adds_no_space(tmp_path):
    stops = "<w:pPr><w:tabs><w:tab w:val=\"left\" w:pos=\"720\"/></w:tabs></w:pPr>"
    path = write_docx(tmp_path / "cv.docx", paragraph(stops, text_run("Role"), TAB, text_run("2019")))
    assert read(path).strip("\n") == "Role 2019"


def test_hyphens_in_a_docx(tmp_path):
    runs = (text_run("well"), NO_BREAK_HYPHEN, text_run("known "), text_run("co"), SOFT_HYPHEN, text_run("operate"))
    assert read(write_docx(tmp_path / "cv.docx", paragraph(*runs))).strip("\n") == "well-known cooperate"


def test_text_in_a_text_box_is_read_once_from_the_choice_not_the_fallback(tmp_path):
    box = ("<mc:AlternateContent><mc:Choice>" + paragraph(text_run("Box text")) + "</mc:Choice>"
           "<mc:Fallback>" + paragraph(text_run("Box text")) + "</mc:Fallback></mc:AlternateContent>")
    text = read(write_docx(tmp_path / "cv.docx", paragraph(text_run("Before")) + box + paragraph(text_run("After"))))
    assert text.count("Box text") == 1 and "Before" in text and "After" in text


def test_a_docx_that_is_not_a_zip_is_a_plain_error(tmp_path):
    path = tmp_path / "cv.docx"
    path.write_text("not a zip")
    with pytest.raises(BookError, match="DOCX file could not be read"):
        read(path)


def test_a_docx_without_the_body_part_is_a_plain_error(tmp_path):
    path = write_docx(tmp_path / "cv.docx", paragraph(text_run("x")), member="word/other.xml")
    with pytest.raises(BookError, match="DOCX file could not be read"):
        read(path)


def test_a_docx_with_broken_xml_is_a_plain_error(tmp_path):
    path = tmp_path / "cv.docx"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(config.DOCX_BODY_PATH, "<w:document><unclosed>")
    with pytest.raises(BookError, match="DOCX file could not be read"):
        read(path)


def test_a_docx_body_over_the_size_limit_is_refused(tmp_path, monkeypatch):
    path = write_docx(tmp_path / "cv.docx", paragraph(text_run("x")))
    monkeypatch.setattr(config, "MAX_MEMBER_BYTES", 10)
    with pytest.raises(BookError, match="too large"):
        read(path)


def test_the_docx_too_large_refusal_is_in_the_debug_log(tmp_path, data_dir, monkeypatch):
    from bookpractice import debuglog, storage
    path = write_docx(tmp_path / "cv.docx", paragraph(text_run("x")))
    monkeypatch.setattr(config, "MAX_MEMBER_BYTES", 10)
    debuglog.setup(data_dir)
    with pytest.raises(BookError):
        read(path)
    debuglog.shutdown()
    assert "the limit is 10" in storage.log_path(data_dir).read_text()


def test_an_entity_in_a_docx_is_not_resolved(tmp_path):
    path = tmp_path / "cv.docx"
    xml = ('<?xml version="1.0"?><!DOCTYPE d [<!ENTITY secret SYSTEM "file:///etc/hostname">]>'
           f'<w:document xmlns:w="{config.WORD_NAMESPACE}"><w:body><w:p><w:r><w:t>&secret;</w:t></w:r></w:p></w:body></w:document>')
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(config.DOCX_BODY_PATH, xml)
    try:
        text = read(path)
    except BookError:
        return
    assert open("/etc/hostname").read().strip() not in text


# --- PDF ----------------------------------------------------------------------------------------

def test_a_pdf_gives_its_text(tmp_path):
    path = write_text_pdf(tmp_path / "cv.pdf", ["Jane Doe", "Support manager (team of 6)"])
    text = read(path)
    assert "Jane Doe" in text and "Support manager (team of 6)" in text


def test_pdf_extension_is_case_insensitive(tmp_path):
    assert "Hello" in read(write_text_pdf(tmp_path / "CV.PDF", ["Hello"]))


def test_a_pdf_with_no_text_gives_an_empty_text(tmp_path):
    assert read(write_blank_pdf(tmp_path / "scan.pdf")).strip() == ""


def test_a_damaged_pdf_is_a_plain_error(tmp_path):
    path = tmp_path / "cv.pdf"
    path.write_bytes(b"%PDF-1.4 this is not a real pdf")
    with pytest.raises(BookError, match="PDF could not be read"):
        read(path)


def test_an_empty_pdf_file_is_a_plain_error(tmp_path):
    path = tmp_path / "cv.pdf"
    path.write_bytes(b"")
    with pytest.raises(BookError, match="PDF could not be read"):
        read(path)


def test_a_password_protected_pdf_is_a_plain_error(tmp_path):
    from pypdf import PdfReader, PdfWriter
    plain = write_text_pdf(tmp_path / "plain.pdf", ["secret"])
    writer = PdfWriter(clone_from=PdfReader(plain))
    writer.encrypt("pw")
    locked = tmp_path / "locked.pdf"
    with open(locked, "wb") as handle:
        writer.write(handle)
    with pytest.raises(BookError, match="PDF could not be read"):
        read(locked)


# --- refusals -----------------------------------------------------------------------------------

def test_an_old_doc_file_has_its_own_message(tmp_path):
    path = tmp_path / "cv.doc"
    path.write_bytes(b"x")
    with pytest.raises(BookError) as error:
        read(path)
    assert str(error.value) == "Old .doc files are not supported. Save it as PDF or DOCX and try again."


@pytest.mark.parametrize("name", ["cv.rtf", "cv.odt", "cv", "cv.pdf.exe", "cv.png"])
def test_other_types_name_the_supported_ones(tmp_path, name):
    path = tmp_path / name
    path.write_bytes(b"x")
    with pytest.raises(BookError, match="PDF, DOCX, TXT and MD"):
        read(path)


@pytest.mark.parametrize("name", ["missing.pdf", "missing.docx", "missing.txt"])
def test_a_missing_file_is_a_plain_error(tmp_path, name):
    with pytest.raises(BookError, match="not found"):
        read(tmp_path / name)


def test_a_folder_is_not_a_resume_file(tmp_path):
    folder = tmp_path / "cv.pdf"
    folder.mkdir()
    with pytest.raises(BookError, match="not found"):
        read(folder)


# --- file size and debug log ------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["cv.txt", "cv.md", "cv.pdf", "cv.docx"])
def test_a_file_over_the_size_limit_is_refused_before_it_is_read(tmp_path, monkeypatch, name):
    path = tmp_path / name
    path.write_bytes(b"x" * 101)
    monkeypatch.setattr(config, "MAX_RESUME_FILE_BYTES", 100)
    with pytest.raises(BookError, match="larger than"):
        read(path)


def test_a_file_at_the_size_limit_is_read(tmp_path, monkeypatch):
    path = tmp_path / "cv.txt"
    path.write_bytes(b"x" * 100)
    monkeypatch.setattr(config, "MAX_RESUME_FILE_BYTES", 100)
    assert read(path) == "x" * 100


def test_the_size_limit_is_ten_megabytes():
    assert config.MAX_RESUME_FILE_BYTES == 10 * 1024 * 1024


def test_the_size_refusal_and_the_extension_refusals_are_in_the_debug_log(tmp_path, data_dir, monkeypatch):
    from bookpractice import debuglog, storage
    debuglog.setup(data_dir)
    big = tmp_path / "cv.txt"
    big.write_bytes(b"x" * 101)
    monkeypatch.setattr(config, "MAX_RESUME_FILE_BYTES", 100)
    for path in (big, tmp_path / "cv.rtf", tmp_path / "cv.doc"):
        with pytest.raises(BookError):
            read(path)
    debuglog.shutdown()
    log = storage.log_path(data_dir).read_text()
    assert "the limit is 100" in log and "unsupported extension '.rtf'" in log and "unsupported extension '.doc'" in log


def test_the_supported_types_message_is_built_from_the_suffix_constants():
    assert config.RESUME_SUPPORTED_TYPES == "PDF, DOCX, TXT and MD"


# --- fixes from review: a zip that understates its size, AES PDFs, unusable paths -----------------

def _understate_body_size(path, declared):
    """Rewrite the uncompressed size that the central directory gives for word/document.xml.

    A central directory entry starts with PK\\x01\\x02, holds the uncompressed size at
    offset 24 and the member name at offset 46.
    """
    data = bytearray(path.read_bytes())
    name = config.DOCX_BODY_PATH.encode()
    start = data.index(b"PK\x01\x02")
    while data[start + 46:start + 46 + len(name)] != name:
        start = data.index(b"PK\x01\x02", start + 1)
    data[start + 24:start + 28] = declared.to_bytes(4, "little")
    path.write_bytes(bytes(data))


def test_a_docx_that_understates_its_body_size_is_refused_with_little_memory(tmp_path):
    # The body is about 30 MB of text, compressed to a small file, but the zip says 100 bytes.
    import tracemalloc
    path = write_docx(tmp_path / "cv.docx", paragraph(text_run("x" * 30_000_000)))
    _understate_body_size(path, 100)
    tracemalloc.start()
    try:
        with pytest.raises(BookError, match="could not be read"):
            read(path)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 5_000_000


def test_a_docx_body_exactly_at_the_limit_is_read(tmp_path, monkeypatch):
    path = write_docx(tmp_path / "cv.docx", paragraph(text_run("hello")))
    with zipfile.ZipFile(path) as archive:
        size = archive.getinfo(config.DOCX_BODY_PATH).file_size
    monkeypatch.setattr(config, "MAX_MEMBER_BYTES", size)
    assert "hello" in read(path)


def test_a_pdf_that_needs_the_cryptography_package_gets_its_own_message(tmp_path, monkeypatch):
    from pypdf.errors import DependencyError

    def needs_cryptography(_path):
        raise DependencyError("cryptography>=3.1 is required for AES algorithm")
    path = write_text_pdf(tmp_path / "cv.pdf", ["hello"])
    monkeypatch.setattr(resume_reader, "PdfReader", needs_cryptography)
    with pytest.raises(BookError, match="encrypted in a way this tool cannot read"):
        read(path)


def test_a_path_with_a_file_name_too_long_to_look_at_is_not_found(tmp_path):
    with pytest.raises(BookError, match="not found"):
        read(tmp_path / ("x" * 300 + ".pdf"))
