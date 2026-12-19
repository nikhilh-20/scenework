"""Reads the plain text of a resume file: PDF, DOCX, TXT or MD.

The type is decided by the file extension. Any failure to open or parse the file
becomes a BookError with a short plain message; the detail goes to the debug log.
"""
import logging
import zipfile
from pathlib import Path

from lxml import etree
from pypdf import PdfReader
from pypdf.errors import DependencyError

from bookpractice import config
from bookpractice.errors import BookError

logger = logging.getLogger(__name__)

_WORD = "{" + config.WORD_NAMESPACE + "}"
_PARAGRAPH, _RUN, _TEXT, _TAB, _BREAK, _NO_BREAK_HYPHEN = (
    _WORD + name for name in ("p", "r", "t", "tab", "br", "noBreakHyphen"))
_FALLBACK = "{" + config.MARKUP_COMPATIBILITY_NAMESPACE + "}Fallback"


def _fail(message, error):
    """Log the detail of a failure and raise the short message for the user."""
    logger.debug("resume file could not be read: %s: %s", type(error).__name__, error, exc_info=True)
    raise BookError(message) from error


def _read_pdf(path):
    """The text of every page of a PDF, one page after the other.

    pypdf raises many kinds of errors on damaged files (not only its own),
    so any error from the library is reported as an unreadable file.
    """
    try:
        return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
    except DependencyError as error:
        # An AES-encrypted PDF (for example one exported with editing restricted) needs the
        # cryptography package, which this tool does not install.
        _fail("The PDF is encrypted in a way this tool cannot read. Save it again without protection, "
              "or as DOCX.", error)
    except Exception as error:
        _fail("The PDF could not be read. It may be damaged or protected with a password.", error)


def _drop_fallbacks(root):
    """Remove every mc:Fallback element.

    A text box is stored twice, as a mc:Choice and as a mc:Fallback copy for older
    readers; keeping only the first means its text is read once.
    """
    for fallback in list(root.iter(_FALLBACK)):
        fallback.getparent().remove(fallback)


def _docx_paragraph_lines(root):
    """One line per paragraph, in document order.

    w:t text is joined; a w:tab inside a run is a space (a w:tab inside the paragraph
    properties only sets a tab stop and holds no text); w:br is a newline; w:noBreakHyphen
    is "-"; w:softHyphen is not matched, so it adds nothing. Only the body is read. Headers and
    footers are in other parts of the file and stay unread.
    """
    _drop_fallbacks(root)
    lines = [""]
    for element in root.iter(_PARAGRAPH, _TEXT, _TAB, _BREAK, _NO_BREAK_HYPHEN):
        if element.tag == _PARAGRAPH:
            lines.append("")
        elif element.tag == _TEXT:
            lines[-1] += element.text or ""
        elif element.tag == _TAB:
            lines[-1] += " " if element.getparent().tag == _RUN else ""
        elif element.tag == _BREAK:
            lines[-1] += "\n"
        else:
            lines[-1] += "-"
    return lines


def _read_docx_xml(path):
    """The bytes of word/document.xml, refused when the size the zip declares is over the limit.

    A crafted zip can declare a small size and hold far more. Python's zipfile cuts the
    output to the declared size and then fails the CRC check (a BadZipFile, reported as a
    damaged file), but a plain read() first asks the decompressor for up to 1 GiB. Reading
    exactly the declared size instead keeps each decompress call that small.
    """
    with zipfile.ZipFile(path) as archive:
        info = archive.getinfo(config.DOCX_BODY_PATH)
        if info.file_size > config.MAX_MEMBER_BYTES:
            logger.debug("%s in %s is %d bytes, the limit is %d", config.DOCX_BODY_PATH, path, info.file_size,
                         config.MAX_MEMBER_BYTES)
            raise BookError("The DOCX file is too large to read.")
        with archive.open(info) as member:
            return member.read(info.file_size)


def _read_docx(path):
    """The text of a DOCX file, read from word/document.xml.

    The XML parser never loads a DTD, resolves entities or reaches the network.
    """
    try:
        parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
        root = etree.fromstring(_read_docx_xml(path), parser)
    except BookError:
        raise
    except Exception as error:
        _fail("The DOCX file could not be read. It may be damaged or not a Word file.", error)
    return "\n".join(_docx_paragraph_lines(root))


def _read_text_file(path):
    """The text of a TXT or MD file, which must be UTF-8 (a leading byte order mark is dropped)."""
    try:
        return path.read_text(encoding="utf-8-sig")
    except (UnicodeDecodeError, OSError) as error:
        _fail("The text file could not be read. Save it as UTF-8 and try again.", error)


def _reader_for(path):
    """The function that reads this file's type; a BookError for a type that is not supported."""
    suffix = path.suffix.lower()
    if suffix == config.RESUME_PDF_SUFFIX:
        return _read_pdf
    if suffix == config.RESUME_DOCX_SUFFIX:
        return _read_docx
    if suffix in config.RESUME_TEXT_SUFFIXES:
        return _read_text_file
    logger.debug("resume file %s has the unsupported extension %r", path, suffix)
    if suffix == config.RESUME_OLD_DOC_SUFFIX:
        raise BookError(config.RESUME_OLD_DOC_MESSAGE)
    raise BookError(f"Resume files must be {config.RESUME_SUPPORTED_TYPES}.")


def _file_size(path):
    """The size of the file at path; a BookError when it is not a file or cannot be looked at.

    Some errors (such as a file name that is too long) are raised by is_file and stat
    rather than answered with False, so they are caught here too.
    """
    try:
        if path.is_file():
            return path.stat().st_size
    except OSError as error:
        logger.debug("resume path %s could not be looked at: %s", path, error)
    else:
        logger.debug("resume path %s is not a file", path)
    raise BookError("The resume file was not found.")


def read_resume_text(file_path):
    """The raw text of the resume file at file_path, before any tidying."""
    path = Path(file_path)
    reader = _reader_for(path)
    size = _file_size(path)
    if size > config.MAX_RESUME_FILE_BYTES:
        logger.debug("resume file %s is %d bytes, the limit is %d", path, size, config.MAX_RESUME_FILE_BYTES)
        raise BookError(f"The resume file is larger than {config.MAX_RESUME_FILE_BYTES // (1024 * 1024)} MB.")
    text = reader(path)
    logger.debug("read %d characters from a %s resume file", len(text), path.suffix.lower())
    return text
