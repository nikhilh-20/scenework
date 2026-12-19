"""Turns the user's resume file into data/resume.txt: plain text.

The resume is optional. Only the tidied text is stored. The program does not remove
anything from it: the user removes personal details from the file before giving it.
The command that runs this prints the number of characters, never the text itself,
so the resume does not enter the main session's context.
"""
import logging
import re

from bookpractice import config, storage
from bookpractice.errors import BookError
from bookpractice.resume_reader import read_resume_text

logger = logging.getLogger(__name__)


def _tidy(text):
    """Unify line endings, remove spaces at the end of each line, turn 3 or more newlines into 2, strip the ends."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def clean_resume_text(raw_text):
    """Tidy the text and return it.

    A text with nothing in it, or one that is longer than config.MAX_RESUME_CHARS, is a BookError.
    """
    text = _tidy(raw_text)
    if not text:
        raise BookError(config.RESUME_NO_TEXT_MESSAGE)
    if len(text) > config.MAX_RESUME_CHARS:
        logger.debug("resume has %d characters, the limit is %d", len(text), config.MAX_RESUME_CHARS)
        raise BookError(f"The resume is longer than {config.MAX_RESUME_CHARS} characters. Use a shorter file.")
    return text


def import_resume(data_dir, file_path):
    """Read the file, clean its text and write data/resume.txt, replacing an earlier resume.

    Returns {"status": "ok", "chars": N}.
    """
    text = clean_resume_text(read_resume_text(file_path))
    storage.write_text_atomic(storage.resume_path(data_dir), text)
    logger.debug("resume saved: %d characters", len(text))
    return {"status": config.STATUS_OK, "chars": len(text)}


def load_resume_text(data_dir):
    """The saved resume text, or None when there is no resume file."""
    path = storage.resume_path(data_dir)
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError) as error:
        logger.debug("resume file %s could not be read: %s", path, error)
        raise BookError(f"A saved file is damaged: {path}.") from error
