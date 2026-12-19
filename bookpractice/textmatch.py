"""Passage matching shared by every quote check (card quotes now, judge quotes later)."""
import logging
import re
import unicodedata

from bookpractice import config

logger = logging.getLogger(__name__)

_SPACED_DASH = " - "


def normalize_for_match(text):
    """Make two spellings of the same words compare equal.

    Curly quotes to straight quotes, en and em dashes to "-", NFKC normalization,
    every run of whitespace to one space, " - " to "-", ends stripped. Case is kept.
    The character map is applied before NFKC because NFKC would turn the double
    prime (\u2033) into two single primes, and it must become one double quote.
    It is applied again after NFKC because NFKC turns some characters (U+FE58,
    U+FE31, U+FE32) into em and en dashes.
    """
    mapped = unicodedata.normalize("NFKC", text.translate(config.MATCH_CHAR_MAP)).translate(config.MATCH_CHAR_MAP)
    return re.sub(r"\s+", " ", mapped).strip().replace(_SPACED_DASH, "-")


def contains_passage(text, passage):
    """True if the normalized passage appears inside the normalized text. An empty passage never matches."""
    wanted = normalize_for_match(passage)
    if not wanted:
        logger.debug("empty passage never matches")
        return False
    found = wanted in normalize_for_match(text)
    if not found:
        logger.debug("passage not found in text: %r", wanted[:config.PREVIEW_CHARS])
    return found


def _word_edge(char, edge_pattern):
    """The boundary rule for one end of a passage: a word character there must not touch another word character."""
    return edge_pattern if re.match(r"\w", char) else ""


def contains_whole_words(text, passage):
    """True if the normalized passage appears in the normalized text starting and ending at word boundaries.

    "pressure" is not found inside "pressured", and "the pressure" is not found
    inside "bathe pressure". An end of the passage that is punctuation needs no
    boundary. An empty passage never matches.
    """
    wanted = normalize_for_match(passage)
    if not wanted:
        logger.debug("empty passage never matches")
        return False
    pattern = _word_edge(wanted[0], r"(?<!\w)") + re.escape(wanted) + _word_edge(wanted[-1], r"(?!\w)")
    found = re.search(pattern, normalize_for_match(text)) is not None
    if not found:
        logger.debug("passage not found as whole words in text: %r", wanted[:config.PREVIEW_CHARS])
    return found


def word_count(text):
    """Number of words, where a word is a run of non-whitespace characters."""
    return len(text.split())
