"""The practice history of a book: an append-only log of grades, overrules and undos.

Nothing in the log is edited or deleted. What counts today (the effective
grades) is worked out by reading the whole log in order.
"""
import json
import logging

from bookpractice import config, storage
from bookpractice.errors import BookError

logger = logging.getLogger(__name__)

# Every record in the file has these two fields besides the ones of its type.
_COMMON_FIELDS = ("type", "time")


def _check_score(score):
    """A score must be a whole number (not true/false) from GRADE_SCORE_MIN to GRADE_SCORE_MAX."""
    if isinstance(score, bool) or not isinstance(score, int) \
            or not config.GRADE_SCORE_MIN <= score <= config.GRADE_SCORE_MAX:
        raise BookError(f"A score must be a whole number from {config.GRADE_SCORE_MIN} "
                        f"to {config.GRADE_SCORE_MAX}.")


def _check_field_values(fields):
    """Check the value of each field that has rules: scene id, setting and score."""
    if "scene_id" in fields:
        storage.validate_scene_id(fields["scene_id"])
    if "setting" in fields and fields["setting"] not in config.SETTINGS:
        raise BookError(f"The setting must be one of {', '.join(config.SETTINGS)}.")
    if "score" in fields:
        _check_score(fields["score"])
    if "card_id" in fields and (not isinstance(fields["card_id"], str) or not fields["card_id"]):
        raise BookError("The card id must be a non-empty string.")


def _check_record(record_type, fields):
    """Reject an unknown type, a missing or extra field, or a bad field value."""
    if record_type not in config.HISTORY_FIELDS:
        raise BookError(f"The history has no record type {record_type!r}.")
    expected = set(config.HISTORY_FIELDS[record_type])
    if set(fields) != expected:
        raise BookError(f"A {record_type} record needs exactly these fields: {', '.join(sorted(expected))}.")
    _check_field_values(fields)


def append_record(data_dir, slug, record_type, fields):
    """Validate a record and append it to the book's history.jsonl. The log adds the "time" field.

    The record is checked on its own, then the whole history plus the new
    record is replayed through the same rules as reading. A record that the
    replay would reject (an overrule or undo of an unknown or undone scene, a
    second grade for one scene) is a BookError and nothing is written.
    """
    _check_record(record_type, fields)
    entries = {}
    for record in [*read_records(data_dir, slug), {"type": record_type, "time": storage.utc_now_iso(), **fields}]:
        _apply(entries, record)
    storage.append_jsonl(storage.history_path(data_dir, slug), {"type": record_type, **fields})
    logger.debug("history of %s: appended %s for scene %s", slug, record_type, fields["scene_id"])


def _parse_line(path, number, line):
    """One history line as a checked record, or a BookError that names the line."""
    try:
        record = json.loads(line)
    except json.JSONDecodeError as error:
        logger.debug("damaged history line %d in %s: %s", number, path, error)
        raise BookError(f"The history file is damaged at line {number}.") from error
    if not isinstance(record, dict) or not set(_COMMON_FIELDS) <= set(record):
        raise BookError(f"The history file is damaged at line {number}.")
    fields = {key: value for key, value in record.items() if key not in _COMMON_FIELDS}
    try:
        _check_record(record["type"], fields)
    except BookError as error:
        logger.debug("history line %d in %s rejected: %s", number, path, error)
        raise BookError(f"The history file has a bad record at line {number}: {error}") from error
    return record


def read_records(data_dir, slug):
    """Every record of the book's history, in the order written. A missing file is an empty history.

    A blank line is unknown content, not something to skip: it is a BookError like any damaged line.
    """
    path = storage.history_path(data_dir, slug)
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [_parse_line(path, number, line) for number, line in enumerate(lines, start=1)]


def _new_entry(record):
    """A scene's entry from its grade or ungraded record. An ungraded scene has no score."""
    return {"scene_id": record["scene_id"], "card_id": record["card_id"], "setting": record["setting"],
            "score": record.get("score"), "time": record["time"]}


def _apply(entries, record):
    """Apply one record to the scenes so far (a dict of scene id -> entry, in order of first record)."""
    scene_id = record["scene_id"]
    if record["type"] in (config.HISTORY_GRADE, config.HISTORY_UNGRADED):
        if scene_id in entries:
            raise BookError(f"The history has two grade records for scene {scene_id}.")
        entries[scene_id] = _new_entry(record)
        return
    if scene_id not in entries:
        raise BookError(f"The history has a {record['type']} record for scene {scene_id}, "
                        "which has no grade record before it.")
    if record["type"] == config.HISTORY_OVERRULE:
        entries[scene_id]["score"] = record["score"]
    else:
        del entries[scene_id]


def _scene_entries(data_dir, slug):
    """The scenes that still count, oldest first.

    A grade record gives a scene its score. A later overrule replaces the score
    (the latest overrule wins), also for a scene the judge could not grade.
    An undo removes the scene completely.
    """
    entries = {}
    for record in read_records(data_dir, slug):
        _apply(entries, record)
    return list(entries.values())


def effective_grades(data_dir, slug):
    """The scenes that have a score, oldest first, as {scene_id, card_id, setting, score, time}.

    A scene the judge could not grade has no score and is left out, unless the
    user overruled it with a score. An undone scene is left out.
    """
    grades = [entry for entry in _scene_entries(data_dir, slug) if entry["score"] is not None]
    logger.debug("history of %s: %d effective grades", slug, len(grades))
    return grades


def practised_scenes(data_dir, slug):
    """Every scene that still counts as practice, oldest first, graded or not.

    The scheduler uses it to vary the setting: a scene the judge could not
    grade was still practised. An undone scene is not included.
    """
    return _scene_entries(data_dir, slug)
