"""Orchestrates the check of one chapter's analyst output and writes the accepted cards.

The files of a chapter always reflect the latest analyst run. A cards file is
never left behind by an older run, and the recall result (which depends on the
cards) is superseded whenever the cards change. Superseded files are moved to
the book's superseded/ folder, never deleted.
"""
import logging

from bookpractice import card_schema, checklog, config, jsonstrict, storage, textmatch
from bookpractice.errors import BookError, SchemaError

logger = logging.getLogger(__name__)


def _result(status, chapter, attempt, cards_kept, problems):
    """The result dict that the command prints and the skill reads."""
    return {"status": status, "chapter": chapter, "attempt": attempt,
            "cards_kept": cards_kept, "problems": problems}


def _log_check(data_dir, slug, check, chapter, attempt, **fields):
    """Append one record to the book's checks.jsonl, tagged with the chapter and attempt."""
    checklog.log_check(data_dir, slug, check, chapter=chapter, attempt=attempt, **fields)


def _check_attempt(attempt):
    """The attempt number must be from 1 to MAX_ANALYST_ATTEMPTS."""
    if not 1 <= attempt <= config.MAX_ANALYST_ATTEMPTS:
        raise BookError(f"The attempt number must be from 1 to {config.MAX_ANALYST_ATTEMPTS}.")


def _chapter_record(data_dir, slug, chapter):
    """The chapter's entry in book.json. A book that was never split or an unknown chapter is a BookError."""
    return storage.find_chapter_record(storage.read_book_manifest(data_dir, slug), chapter)


def _read_chapter_text(data_dir, slug, chapter):
    """Return the chapter's text."""
    record = _chapter_record(data_dir, slug, chapter)
    return (storage.book_dir(data_dir, slug) / record["text_file"]).read_text(encoding="utf-8")


def _supersede_and_log(data_dir, slug, chapter, attempt, paths):
    """Move each existing file to superseded/ and log each move in checks.jsonl. Returns how many moved."""
    return checklog.supersede_and_log(data_dir, slug, paths, chapter=chapter, attempt=attempt)


def _supersede_recall_files(data_dir, slug, chapter, attempt):
    """Supersede the recall result and the recall report: both depend on the cards."""
    _supersede_and_log(data_dir, slug, chapter, attempt, [storage.recall_path(data_dir, slug, chapter),
                                                          storage.raw_recall_path(data_dir, slug, chapter)])


def _supersede_cards_and_recall_files(data_dir, slug, chapter, attempt):
    """Supersede the cards file and everything that depends on it."""
    _supersede_and_log(data_dir, slug, chapter, attempt, [storage.cards_path(data_dir, slug, chapter)])
    _supersede_recall_files(data_dir, slug, chapter, attempt)


def _load_raw_cards(data_dir, slug, chapter, attempt):
    """Read the analyst's reply file and return its raw cards, or raise SchemaError."""
    path = storage.raw_analyst_path(data_dir, slug, chapter, attempt)
    return card_schema.validate_analyst_output(jsonstrict.load_object(path), chapter)


def _build_card(chapter, index, card):
    """A card as stored in cards/NN.json: id and chapter first, then the analyst's fields."""
    return {"id": config.CARD_ID_FORMAT.format(chapter=chapter, index=index), "chapter": chapter,
            **{field: card[field] for field in config.CARD_FIELDS}}


def _decide(attempt, passed):
    """Return (status, kept flags): which cards are kept and the status of this attempt.

    All quotes found: all kept. A quote missing with attempts left: none kept, retry.
    A quote missing on the last attempt: the cards with a found quote are kept.
    """
    if all(passed):
        return config.STATUS_ACCEPTED, [True] * len(passed)
    if attempt < config.MAX_ANALYST_ATTEMPTS:
        return config.STATUS_RETRY, [False] * len(passed)
    return config.STATUS_ACCEPTED_WITH_DROPS, list(passed)


def _kept_cards(chapter, raw_cards, kept_flags):
    """Number the kept cards in order. Returns the stored cards."""
    kept = [card for card, keep in zip(raw_cards, kept_flags) if keep]
    return [_build_card(chapter, index, card) for index, card in enumerate(kept, start=1)]


def _ids_by_raw_position(stored_cards, kept_flags):
    """For each raw card, the id it was given, or None if it was not kept."""
    ids = iter(card["id"] for card in stored_cards)
    return [next(ids) if keep else None for keep in kept_flags]


def _log_quote_checks(data_dir, slug, chapter, attempt, raw_cards, passed, card_ids):
    """One checks.jsonl record per card; kept cards carry the id they were given."""
    for index, (card, ok, card_id) in enumerate(zip(raw_cards, passed, card_ids), start=1):
        _log_check(data_dir, slug, config.CHECK_CARD_QUOTE, chapter, attempt, card_index=index,
                   card_id=card_id, technique=card["technique"], quote=card["quote"], passed=ok)


def _log_drops(data_dir, slug, chapter, attempt, raw_cards, passed):
    """Log each card that is dropped on the last attempt."""
    for card, ok in zip(raw_cards, passed):
        if not ok:
            logger.debug("chapter %d: dropping card %r, quote not found", chapter, card["technique"])
            _log_check(data_dir, slug, config.CHECK_CARD_DROPPED, chapter, attempt,
                       technique=card["technique"], quote=card["quote"],
                       reason="quote not found in chapter after the last attempt")


def _finish(data_dir, slug, chapter, attempt, status, stored_cards, problems):
    """Make the files match the outcome, log the outcome and return the result dict.

    Cards are written only for an accepted outcome, after the cards of an earlier
    run and the files that depend on them are superseded. Any other outcome
    leaves no cards file. Nothing is deleted.
    """
    if status in (config.STATUS_ACCEPTED, config.STATUS_ACCEPTED_WITH_DROPS):
        _supersede_cards_and_recall_files(data_dir, slug, chapter, attempt)
        storage.write_json_atomic(storage.cards_path(data_dir, slug, chapter),
                                  {"schema_version": config.SCHEMA_VERSION, "chapter": chapter,
                                   "cards": stored_cards})
    else:
        _supersede_cards_and_recall_files(data_dir, slug, chapter, attempt)
    card_ids = [card["id"] for card in stored_cards]
    _log_check(data_dir, slug, config.CHECK_CARDS_RESULT, chapter, attempt, status=status,
               cards_kept=len(card_ids), card_ids=card_ids, problems=problems)
    logger.debug("chapter %d attempt %d: %s, %d cards kept, %d problems",
                 chapter, attempt, status, len(card_ids), len(problems))
    return _result(status, chapter, attempt, len(card_ids), problems)


def _schema_failure(data_dir, slug, chapter, attempt, error):
    """A reply that breaks the format is never repaired: retry while attempts remain, else give up."""
    _log_check(data_dir, slug, config.CHECK_ANALYST_SCHEMA, chapter, attempt,
               passed=False, problems=error.problems)
    status = config.STATUS_FAILED if attempt >= config.MAX_ANALYST_ATTEMPTS else config.STATUS_RETRY
    logger.debug("chapter %d attempt %d: schema failure (%d problems), status %s",
                 chapter, attempt, len(error.problems), status)
    return _finish(data_dir, slug, chapter, attempt, status, [], error.problems)


def check_chapter(data_dir, slug, chapter, attempt):
    """Check one analyst reply and, if it is good enough, write the chapter's cards.

    Statuses: "accepted" (every quote found, file written), "retry" (a schema
    problem or a quote not found, attempts remain), "failed" (schema problem on
    the last attempt) and "accepted_with_drops" (last attempt: cards with a
    missing quote are dropped, the rest are written). After "retry" and
    "failed" there is no cards file. Files of an earlier run that are replaced
    are moved to superseded/, never deleted. Old files of a fresh run are moved
    earlier, by reset_chapter.
    """
    _check_attempt(attempt)
    chapter_text = _read_chapter_text(data_dir, slug, chapter)
    try:
        raw_cards = _load_raw_cards(data_dir, slug, chapter, attempt)
    except SchemaError as error:
        return _schema_failure(data_dir, slug, chapter, attempt, error)
    passed = [textmatch.contains_passage(chapter_text, card["quote"]) for card in raw_cards]
    status, kept_flags = _decide(attempt, passed)
    stored = _kept_cards(chapter, raw_cards, kept_flags)
    _log_quote_checks(data_dir, slug, chapter, attempt, raw_cards, passed,
                      _ids_by_raw_position(stored, kept_flags))
    if status == config.STATUS_ACCEPTED_WITH_DROPS:
        _log_drops(data_dir, slug, chapter, attempt, raw_cards, passed)
    problems = [config.QUOTE_NOT_FOUND_PROBLEM.format(quote=card["quote"])
                for card, ok in zip(raw_cards, passed) if not ok]
    return _finish(data_dir, slug, chapter, attempt, status, stored, problems)


def reset_chapter(data_dir, slug, chapter):
    """Start a chapter afresh: supersede its cards, recall files and every analyst reply.

    The skill calls this before it starts the analyst for the chapter. The
    analyst's new replies are written to files that never overwrite, so the old
    reply files must be out of the way first. Other chapters are not touched.
    """
    _chapter_record(data_dir, slug, chapter)
    paths = [storage.cards_path(data_dir, slug, chapter), storage.recall_path(data_dir, slug, chapter),
             storage.raw_recall_path(data_dir, slug, chapter),
             *storage.raw_analyst_paths(data_dir, slug, chapter)]
    moved = _supersede_and_log(data_dir, slug, chapter, None, paths)
    logger.debug("chapter %d reset: %d files superseded", chapter, moved)
    return {"status": config.STATUS_RESET, "chapter": chapter, "superseded": moved}
