"""Small rules that the analyst output and the recall output both use to check their JSON.

Each rule returns a list of problem strings (empty when the value is fine), so
the callers can collect every problem and report them together.
"""
import logging

from bookpractice import config
from bookpractice.textmatch import word_count

logger = logging.getLogger(__name__)


def _problem(message):
    """Log a failed rule at DEBUG and return the message as a one-item list."""
    logger.debug("rule failed: %s", message)
    return [message]


def check_exact_keys(obj, expected, label):
    """The object has exactly the expected keys: nothing missing, nothing extra."""
    problems = []
    missing = sorted(set(expected) - set(obj))
    extra = sorted(set(obj) - set(expected))
    if missing:
        problems += _problem(f"{label}: missing key(s) {', '.join(missing)}")
    if extra:
        problems += _problem(f"{label}: unexpected key(s) {', '.join(extra)}")
    return problems


def check_chapter_number(value, expected):
    """The chapter is a real integer (not true/false) and equals the chapter that was asked for."""
    if isinstance(value, bool) or not isinstance(value, int):
        return _problem(f"chapter must be an integer, got {value!r}")
    if value != expected:
        return _problem(f"chapter must be {expected}, got {value}")
    return []


def check_text(value, label, max_chars=None):
    """The value is a string that is not empty after stripping, and not longer than max_chars."""
    if not isinstance(value, str):
        return _problem(f"{label} must be a string")
    if not value.strip():
        return _problem(f"{label} is empty")
    if max_chars is not None and len(value) > max_chars:
        return _problem(f"{label} is longer than {max_chars} characters")
    return []


def check_passage_shape(value, label, min_words, max_words):
    """A passage copied from a text: word count in range and no "..." or ellipsis character."""
    problems = []
    words = word_count(value)
    if not min_words <= words <= max_words:
        problems += _problem(f"{label} has {words} words; it must have {min_words} to {max_words}")
    if any(ellipsis in value for ellipsis in config.ELLIPSES):
        problems += _problem(f'{label} contains "..." or an ellipsis; it must be one continuous passage')
    return problems
