"""Checks the recall-checker's report on one chapter and writes the recall result."""
import logging

from bookpractice import config, jsonstrict, storage, textmatch
from bookpractice.errors import SchemaError
from bookpractice.schema_rules import (check_chapter_number, check_exact_keys, check_passage_shape,
                                       check_text)

logger = logging.getLogger(__name__)


def _load_inputs(data_dir, slug, chapter):
    """Return (key lessons text, set of card ids) or raise SchemaError if either file is missing."""
    record = storage.find_chapter_record(storage.read_book_manifest(data_dir, slug), chapter)
    if not record["key_lessons_file"]:
        logger.debug("chapter %d has no key lessons file", chapter)
        raise SchemaError([f"Chapter {chapter} has no key lessons file"])
    lessons_path = storage.book_dir(data_dir, slug) / record["key_lessons_file"]
    cards_file = storage.cards_path(data_dir, slug, chapter)
    if not cards_file.is_file():
        logger.debug("chapter %d has no cards file at %s", chapter, cards_file)
        raise SchemaError([f"Chapter {chapter} has no cards file yet"])
    card_ids = {card["id"] for card in storage.read_json(cards_file)["cards"]}
    logger.debug("chapter %d: %d cards to match against", chapter, len(card_ids))
    return lessons_path.read_text(encoding="utf-8"), card_ids


def _covered_by_problems(covered_by, card_ids, label):
    """covered_by is a list of strings, each the id of a card of this chapter, with no id repeated."""
    if not isinstance(covered_by, list):
        return [f"{label} covered_by must be a list"]
    problems = []
    for card_id in covered_by:
        if not isinstance(card_id, str):
            problems.append(f"{label} covered_by holds a value that is not a string: {card_id!r}")
        elif card_id not in card_ids:
            problems.append(f"{label} covered_by names an unknown card id: {card_id}")
        elif covered_by.count(card_id) > 1 and f"{label} covered_by repeats the card id: {card_id}" not in problems:
            problems.append(f"{label} covered_by repeats the card id: {card_id}")
    return problems


def _lesson_text_problems(lesson, label, lessons_text):
    """The lesson is a short continuous passage that really appears in the key lessons file."""
    problems = check_text(lesson, label)
    if problems:
        return problems
    problems = check_passage_shape(lesson, label, config.LESSON_MIN_WORDS, config.LESSON_MAX_WORDS)
    if not textmatch.contains_passage(lessons_text, lesson):
        problems.append(f"{label} is not found in the key lessons file: {lesson}")
    return problems


def _lesson_problems(item, number, lessons_text, card_ids):
    """Every format problem of one lesson entry."""
    label = f"lesson {number}"
    if not isinstance(item, dict):
        return [f"{label} must be an object"]
    problems = check_exact_keys(item, config.LESSON_KEYS, label)
    if "lesson" in item:
        problems.extend(_lesson_text_problems(item["lesson"], label, lessons_text))
    if "practicable" in item and not isinstance(item["practicable"], bool):
        problems.append(f"{label} practicable must be true or false")
    if "covered_by" in item:
        problems.extend(_covered_by_problems(item["covered_by"], card_ids, label))
    return problems


def _validate_report(report, chapter, lessons_text, card_ids):
    """Collect every problem of the report; raise one SchemaError if there are any."""
    problems = check_exact_keys(report, config.RECALL_KEYS, "output")
    if "chapter" in report:
        problems.extend(check_chapter_number(report["chapter"], chapter))
    lessons = report.get("lessons")
    if "lessons" in report and (not isinstance(lessons, list) or not lessons):
        problems.append("lessons must be a non-empty list")
    elif "lessons" in report:
        for number, item in enumerate(lessons, start=1):
            problems.extend(_lesson_problems(item, number, lessons_text, card_ids))
    if problems:
        raise SchemaError(problems)
    return lessons


def _summarize(chapter, lessons):
    """The recall result: counts and the practicable lessons that no card covers."""
    practicable = [item for item in lessons if item["practicable"]]
    gaps = [item["lesson"] for item in practicable if not item["covered_by"]]
    return {"schema_version": config.SCHEMA_VERSION, "chapter": chapter, "lessons": lessons,
            "practicable": len(practicable), "covered": len(practicable) - len(gaps), "gaps": gaps}


def _log_recall(data_dir, slug, chapter, **fields):
    """Append the one recall_result record of this check to the book's checks.jsonl."""
    storage.append_jsonl(storage.checks_log_path(data_dir, slug),
                         {"check": config.CHECK_RECALL_RESULT, "chapter": chapter, **fields})


def check_recall(data_dir, slug, chapter):
    """Check raw/recall-NN.json, write recall/NN.json and return the counts and the gaps.

    Any problem raises one SchemaError listing all of them. Nothing is retried
    here; the skill decides what to do next.
    """
    try:
        lessons_text, card_ids = _load_inputs(data_dir, slug, chapter)
        report = jsonstrict.load_object(storage.raw_recall_path(data_dir, slug, chapter))
        lessons = _validate_report(report, chapter, lessons_text, card_ids)
    except SchemaError as error:
        logger.debug("chapter %d: recall report rejected with %d problems", chapter, len(error.problems))
        _log_recall(data_dir, slug, chapter, status=config.STATUS_REJECTED, problems=error.problems)
        raise
    summary = _summarize(chapter, lessons)
    storage.write_json_atomic(storage.recall_path(data_dir, slug, chapter), summary)
    _log_recall(data_dir, slug, chapter, status=config.STATUS_OK, practicable=summary["practicable"],
                covered=summary["covered"], gaps=summary["gaps"])
    logger.debug("chapter %d: recall accepted, %d practicable, %d covered, %d gaps", chapter,
                 summary["practicable"], summary["covered"], len(summary["gaps"]))
    return {"status": config.STATUS_OK, "chapter": chapter, "practicable": summary["practicable"],
            "covered": summary["covered"], "gaps": summary["gaps"]}
