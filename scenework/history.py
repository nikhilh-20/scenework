"""The practice history of a book: an append-only log of grades, overrules and undos.

Nothing in the log is edited or deleted. What counts today (the effective
grades) is worked out by reading the whole log in order. A scene has one grade
record per card (a pair scene has two), so an entry is named by its scene and its card.
"""
import json
import logging

from scenework import config, storage
from scenework.errors import BookError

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


def _check_record(record_type, fields, current_only=False):
    """Reject an unknown type, a missing or extra field, or a bad field value.

    The fields must be exactly one of the shapes of the type (config.HISTORY_FIELDS). A record that is
    being written (current_only=True) must have the first, current shape; a record that is read may
    have an older shape too.
    """
    if record_type not in config.HISTORY_FIELDS:
        raise BookError(f"The history has no record type {record_type!r}.")
    shapes = config.HISTORY_FIELDS[record_type]
    allowed = shapes[:1] if current_only else shapes
    if set(fields) not in [set(shape) for shape in allowed]:
        expected = " or ".join(", ".join(sorted(shape)) for shape in allowed)
        raise BookError(f"A {record_type} record needs exactly these fields: {expected}.")
    _check_field_values(fields)


def append_record(data_dir, slug, record_type, fields):
    """Validate one record and append it to the book's history.jsonl. See append_records."""
    append_records(data_dir, slug, record_type, [fields])


def append_records(data_dir, slug, record_type, fields_list):
    """Validate records of one type and append them to the book's history.jsonl. The log adds the "time" field.

    Each record is checked on its own, then the whole history plus all the new
    records is replayed through the same rules as reading. If any record would be
    rejected (an overrule or undo of an unknown or undone scene, a second grade for
    one card of a scene), it is a BookError and nothing is written, so the two grade
    records of a pair scene are never written one without the other.
    """
    for fields in fields_list:
        _check_record(record_type, fields, current_only=True)
    now = storage.utc_now_iso()
    entries = {}
    for record in [*read_records(data_dir, slug),
                   *({"type": record_type, "time": now, **fields} for fields in fields_list)]:
        _apply(entries, record)
    storage.append_jsonl_many(storage.history_path(data_dir, slug),
                              [{"type": record_type, **fields} for fields in fields_list])
    for fields in fields_list:
        logger.debug("history of %s: appended %s for scene %s (card %s)", slug, record_type, fields["scene_id"],
                     fields.get("card_id"))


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
    """An entry from a grade or ungraded record. An ungraded card has no score."""
    return {"scene_id": record["scene_id"], "card_id": record["card_id"], "setting": record["setting"],
            "score": record.get("score"), "time": record["time"]}


def _scene_keys(entries, scene_id):
    """The (scene id, card id) keys of the entries of one scene, in the order they were recorded."""
    return [key for key in entries if key[0] == scene_id]


def _overruled_key(entries, record):
    """The key of the entry an overrule applies to.

    A record with a card id names its entry. An older record without one applies to the scene's only
    card; if the scene has more than one card it is a BookError, because it does not say which one it is for.
    """
    scene_id = record["scene_id"]
    if "card_id" in record:
        return scene_id, record["card_id"]
    keys = _scene_keys(entries, scene_id)
    if len(keys) > 1:
        raise BookError(f"The history has an overrule for scene {scene_id} without a card id, "
                        "but the scene has more than one card.")
    return keys[0]


def _apply(entries, record):
    """Apply one record to the entries so far (a dict of (scene id, card id) -> entry, in the order recorded)."""
    scene_id = record["scene_id"]
    if record["type"] in (config.HISTORY_GRADE, config.HISTORY_UNGRADED):
        key = (scene_id, record["card_id"])
        if key in entries:
            raise BookError(f"The history has two grade records for scene {scene_id} and card {record['card_id']}.")
        entries[key] = _new_entry(record)
        return
    if not _scene_keys(entries, scene_id):
        raise BookError(f"The history has a {record['type']} record for scene {scene_id}, "
                        "which has no grade record before it.")
    if record["type"] == config.HISTORY_OVERRULE:
        key = _overruled_key(entries, record)
        if key not in entries:
            raise BookError(f"The history has an overrule for card {key[1]} of scene {scene_id}, "
                            "which has no grade record for that card.")
        entries[key]["score"] = record["score"]
    else:
        for key in _scene_keys(entries, scene_id):
            del entries[key]


def _scene_entries(data_dir, slug):
    """The (scene, card) entries that still count, oldest first.

    A grade record gives a card of a scene its score. A later overrule replaces the score
    (the latest overrule wins), also for a card the judge could not grade. An undo removes
    every card of the scene.
    """
    entries = {}
    for record in read_records(data_dir, slug):
        _apply(entries, record)
    return list(entries.values())


def effective_grades(data_dir, slug):
    """The cards of scenes that have a score, oldest first, as {scene_id, card_id, setting, score, time}.

    A scene has one entry per card. A card the judge could not grade has no score and is left out,
    unless the user overruled it with a score. An undone scene is left out.
    """
    grades = [entry for entry in _scene_entries(data_dir, slug) if entry["score"] is not None]
    logger.debug("history of %s: %d effective grades", slug, len(grades))
    return grades


def practised_scenes(data_dir, slug):
    """Every card of every scene that still counts as practice, oldest first, graded or not.

    A scene has one entry per card. The scheduler uses it to vary the setting: a scene the judge
    could not grade was still practised. An undone scene is not included.
    """
    return _scene_entries(data_dir, slug)
