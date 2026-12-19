"""Checks that the sections match the table of contents. Each check returns a result record."""
import logging

from bookpractice import config
from bookpractice.sections import normalize_text

logger = logging.getLogger(__name__)


def _result(name, passed, detail):
    """One check result record."""
    return {"name": name, "passed": passed, "detail": detail}


def _label(chapter):
    """How a chapter is named in a check message: its number and title."""
    return f"chapter {chapter.number} ({chapter.title})"


def _failures_result(name, failures, ok_detail):
    """Build a result: failed with the listed problems, or passed with ok_detail."""
    if failures:
        return _result(name, False, "; ".join(failures))
    return _result(name, True, ok_detail)


def toc_targets_exist(resolved):
    """Every TOC entry points to a file in the reading order and to an anchor that exists."""
    failures = [f"TOC entry '{item.entry.title}': {item.problem}" for item in resolved if item.problem]
    return _failures_result(config.CHECK_TOC_TARGETS, failures, f"all {len(resolved)} entries found")


def toc_in_reading_order(resolved):
    """Positions of the located entries never decrease from one TOC entry to the next."""
    failures, previous = [], None
    for item in resolved:
        if item.position is None:
            continue
        if previous is not None and item.position < previous.position:
            failures.append(f"TOC entry '{item.entry.title}' comes before '{previous.entry.title}' in the book")
        previous = item
    return _failures_result(config.CHECK_TOC_ORDER, failures, "table of contents is in reading order")


def at_least_one_chapter(chapters):
    """The split found at least one chapter."""
    if not chapters:
        return _result(config.CHECK_HAS_CHAPTER, False, "no chapters were found")
    return _result(config.CHECK_HAS_CHAPTER, True, f"{len(chapters)} chapters found")


def chapter_min_words(chapters):
    """Each chapter's text (key lessons excluded) has at least MIN_CHAPTER_WORDS words."""
    failures = [f"{_label(c)} has {c.word_count} words, fewer than {config.MIN_CHAPTER_WORDS}"
                for c in chapters if c.word_count < config.MIN_CHAPTER_WORDS]
    return _failures_result(config.CHECK_MIN_WORDS, failures,
                            f"every chapter has at least {config.MIN_CHAPTER_WORDS} words")


def _leading_tokens(blocks, limit):
    """The first `limit` normalized words of a run of blocks."""
    tokens = []
    for block in blocks:
        tokens.extend(normalize_text(block.text).split())
        if len(tokens) >= limit:
            break
    return tokens[:limit]


def chapter_title_at_start(chapters):
    """Each title word appears in the first TITLE_SEARCH_TOKENS words of the chapter.

    A chapter whose start does not mention its title usually means the table of
    contents points to the wrong place in the book.
    """
    failures = []
    for chapter in chapters:
        title_tokens = normalize_text(chapter.title).split()
        if not title_tokens:
            failures.append(f"{_label(chapter)} has a title with no words")
            continue
        leading = set(_leading_tokens(chapter.text_blocks, config.TITLE_SEARCH_TOKENS))
        missing = [token for token in title_tokens if token not in leading]
        if missing:
            failures.append(f"{_label(chapter)} does not start with its title; missing words: {' '.join(missing)}")
    return _failures_result(config.CHECK_TITLE_AT_START, failures, "every chapter starts with its title")


def run_checks(resolved, chapters):
    """Run every check, log each result, and return the list of results."""
    results = [
        toc_targets_exist(resolved),
        toc_in_reading_order(resolved),
        at_least_one_chapter(chapters),
        chapter_min_words(chapters),
        chapter_title_at_start(chapters),
    ]
    for result in results:
        logger.debug("check %s: %s (%s)", result["name"], "passed" if result["passed"] else "FAILED",
                     result["detail"])
    return results
