"""Checks that a book file is a supported type and picks the reader for it."""
import logging
from pathlib import Path

from bookpractice import config, epub_reader, pdf_reader
from bookpractice.errors import BookError

logger = logging.getLogger(__name__)

# The reader for each book file type, chosen by the file extension.
_READERS = {
    config.EPUB_SUFFIX: epub_reader.read_book,
    config.PDF_SUFFIX: pdf_reader.read_book,
}


def reader_for(path):
    """The function that reads the book at path, chosen by its extension (any letter case).

    Raises BookError for a type that is not supported and for a file that does not exist,
    before the file is opened.
    """
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in _READERS:
        logger.debug("book file %s has the unsupported extension %r", path, suffix)
        raise BookError(config.UNSUPPORTED_BOOK_MESSAGE.format(suffix=path.suffix))
    if not path.is_file():
        raise BookError(f"The book file was not found: {path}.")
    logger.debug("book file %s is read as %s", path, suffix)
    return _READERS[suffix]
