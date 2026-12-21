"""Checks and accepts the ideal conversation that is shown after a graded scene.

The ideal writer's reply is saved by a hook to raw/ideal-<scene id>-aK.json.
check_ideal checks its shape and, when it is fine, writes the conversation as a
transcript file, so a fresh judge can read it like any transcript (the judge is
not told that it is an ideal conversation). The judge's reply is saved to
raw/ideal-grade-<scene id>-aK.json. accept_ideal accepts the conversation only when
that judge gave the top score to every card of the scene and said the other person stayed
in character and was fair. A reply that fails is never repaired; the writer is asked again, and after
MAX_IDEAL_ATTEMPTS there is no ideal conversation for the scene. The real score of
the scene is never changed: nothing here touches the history.
Both commands print techniques and grades, so they refuse to run while a scene is in play.
"""
import json
import logging

from scenework import (checklog, config, grade_schema, grading, ideal_schema, jsonstrict, scene_state, storage,
                       transcript)
from scenework.errors import BookError, SchemaError

logger = logging.getLogger(__name__)


def _open_scene_slug(data_dir, scene_id, attempt):
    """The slug of a scene that may get an ideal conversation now. Anything else is a BookError.

    The scene must have an accepted grade (a scene logged as ungraded has no
    grade file) and must not have an accepted ideal conversation yet.
    """
    grading.require_no_scene(data_dir)
    grading.check_attempt(attempt, config.MAX_IDEAL_ATTEMPTS)
    slug = storage.find_scene_book(data_dir, scene_id)
    if not storage.scene_grade_path(data_dir, slug, scene_id).is_file():
        raise BookError(f"The scene {scene_id} has no accepted grade, so it has no ideal conversation.")
    if storage.scene_ideal_path(data_dir, slug, scene_id).exists():
        raise BookError(f"The scene {scene_id} already has an ideal conversation.")
    return slug


def _card_ids(key):
    """The ids of the cards of an answer key, in the key's order."""
    return [card["id"] for card in key["cards"]]


def _opening_line(real_lines, scene_id):
    """The text of the first line of the real transcript, which is the partner's opening line."""
    if not real_lines or real_lines[0]["speaker"] != config.SPEAKER_PARTNER:
        raise BookError(f"The transcript of the scene {scene_id} does not start with the partner's line.")
    return real_lines[0]["text"]


def _log_result(data_dir, slug, check, scene_id, attempt, status, problems):
    """Append the result of one step to the book's checks.jsonl."""
    checklog.log_check(data_dir, slug, check, scene_id=scene_id, attempt=attempt, status=status,
                       problems=problems)


def _reject(data_dir, slug, check, scene_id, attempt, problems):
    """The reply is bad: ask for another version, or on the last attempt give up on the ideal conversation."""
    status = config.STATUS_RETRY if attempt < config.MAX_IDEAL_ATTEMPTS else config.STATUS_FAILED
    logger.debug("%s of %s attempt %d: %s with %d problems", check, scene_id, attempt, status, len(problems))
    _log_result(data_dir, slug, check, scene_id, attempt, status, problems)
    return {"status": status, "problems": problems}


# --- The writer's reply: check it and write the transcript the judge reads ---

def _load_reply(path):
    """(the agent's reply or None, the problems of loading it). A missing or unclean file gives problems."""
    try:
        return jsonstrict.load_object(path), []
    except SchemaError as error:
        return None, error.problems


def _judge_transcript_text(ideal_lines):
    """The ideal lines as transcript text: one JSON line each with time, speaker, turn and text.

    The opening partner line is turn 0, and the user line and the partner line
    that answers it both carry the user line's number, as in a real transcript.
    The notes and the "replaces" values are left out, so the judge sees only what a real transcript has.
    """
    time = storage.utc_now_iso()
    records = [{"time": time, "speaker": line["speaker"], "turn": (position + 1) // 2, "text": line["text"]}
               for position, line in enumerate(ideal_lines)]
    return "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records)


def _write_judge_transcript(data_dir, slug, scene_id, attempt, ideal_lines):
    """Write the transcript the judge reads. It is never overwritten, so a second check is refused."""
    path = storage.raw_ideal_transcript_path(data_dir, slug, scene_id, attempt)
    try:
        storage.write_text_new(path, _judge_transcript_text(ideal_lines))
    except FileExistsError:
        raise BookError(f"The ideal conversation of attempt {attempt} was already checked.") from None
    return path


def check_ideal(data_dir, scene_id, attempt):
    """Check raw/ideal-<scene id>-aK.json and write the transcript for the judge.

    Statuses: "ok" (the result has "judge_transcript", the path the judge reads),
    "retry" (a problem and attempts remain) and "failed" (a problem on the last attempt).
    """
    slug = _open_scene_slug(data_dir, scene_id, attempt)
    card_ids = _card_ids(scene_state.load_key(data_dir, slug, scene_id))
    real_lines = transcript.read_lines(data_dir, slug, scene_id)
    opening = _opening_line(real_lines, scene_id)
    ideal, problems = _load_reply(storage.raw_ideal_path(data_dir, slug, scene_id, attempt))
    if ideal is not None:
        problems = ideal_schema.ideal_problems(ideal, scene_id, card_ids, opening,
                                               transcript.user_texts(real_lines))
    if problems:
        return _reject(data_dir, slug, config.CHECK_IDEAL_CHECK, scene_id, attempt, problems)
    path = _write_judge_transcript(data_dir, slug, scene_id, attempt, ideal["lines"])
    logger.debug("ideal of %s attempt %d passed; judge transcript %s", scene_id, attempt, path)
    _log_result(data_dir, slug, config.CHECK_IDEAL_CHECK, scene_id, attempt, config.STATUS_OK, [])
    return {"status": config.STATUS_OK, "judge_transcript": str(path.resolve())}


# --- The judge's reply: check it and accept the conversation -----------------

def _ideal_user_texts(ideal_lines):
    """The text of each user line of the ideal conversation, in order."""
    return [line["text"] for line in ideal_lines if line["speaker"] == config.SPEAKER_USER]


def _verdict_problems(grade):
    """What the judge found, in words the writer can act on. Empty when every card has the top score and the
    partner was fine.

    Only called for a grade that already passed its format check.
    """
    problems = [f"the judge scored card {item['card_id']} {item['score']} of {config.GRADE_SCORE_MAX}: {item['summary']}"
                for item in grade["grades"] if item["score"] != config.GRADE_SCORE_MAX]
    if not grade["partner_in_character"]:
        problems.append(f"the judge said the other person did not stay in character: {grade['partner_notes']}")
    if not grade["partner_fair"]:
        problems.append(f"the judge said the other person was not fair: {grade['partner_notes']}")
    return problems


def _judge_problems(data_dir, slug, scene_id, attempt, card_ids, user_texts):
    """(the judge's reply or None, its problems) for the ideal conversation.

    The reply is checked like a real grade, against the ideal's user lines. A reply that is
    not usable is a problem on its own; one that is usable but does not give every card the top score is a
    problem too.
    """
    grade, problems = _load_reply(storage.raw_ideal_grade_path(data_dir, slug, scene_id, attempt))
    if grade is None:
        return None, problems
    grading.log_quote_checks(data_dir, slug, scene_id, attempt, grade, user_texts, ideal=True)
    problems = grade_schema.grade_problems(grade, scene_id, card_ids, user_texts)
    if problems:
        return grade, [f"the judge's grade could not be used: {problem}" for problem in problems]
    return grade, _verdict_problems(grade)


def _shown_lines(ideal_lines):
    """The lines as the user is shown them. A user line also gets "your_line": the real line it replaces
    (its "replaces" value, already checked against the transcript), or None when it is a new exchange."""
    shown = []
    for line in ideal_lines:
        if line["speaker"] == config.SPEAKER_USER:
            shown.append({"speaker": line["speaker"], "text": line["text"], "note": line["note"],
                          "your_line": line["replaces"]})
        else:
            shown.append({"speaker": line["speaker"], "text": line["text"]})
    return shown


def _accept(data_dir, slug, scene_id, attempt, ideal, grade):
    """The conversation is good: save it, and return what the user is shown.

    Everything the result needs is read before the file is written, so a failed
    read never leaves an accepted conversation that was not shown.
    """
    cards = scene_state.load_key(data_dir, slug, scene_id)["cards"]
    brief = storage.read_json(storage.scene_brief_path(data_dir, slug, scene_id))
    result = {"status": config.STATUS_OK, "techniques": [card["technique"] for card in cards],
              "counterpart_role": brief["counterpart_role"],
              "lines": _shown_lines(ideal["lines"]), "takeaway": ideal["takeaway"]}
    try:
        storage.write_json_new(storage.scene_ideal_path(data_dir, slug, scene_id), {
            "scene_id": scene_id, "card_ids": ideal["card_ids"], "attempt": attempt, "lines": ideal["lines"],
            "takeaway": ideal["takeaway"], "judge_summaries": [item["summary"] for item in grade["grades"]],
            "accepted_at": storage.utc_now_iso()})
    except FileExistsError:
        raise BookError(f"The scene {scene_id} already has an ideal conversation.") from None
    _log_result(data_dir, slug, config.CHECK_IDEAL_ACCEPT, scene_id, attempt, config.STATUS_OK, [])
    logger.debug("ideal of %s accepted from attempt %d", scene_id, attempt)
    return result


def accept_ideal(data_dir, scene_id, attempt):
    """Check raw/ideal-grade-<scene id>-aK.json and accept the ideal conversation of that attempt.

    The conversation must have passed check_ideal first (its transcript file exists).
    Statuses: "ok" (saved as scenes/<scene id>.ideal.json; the result has the techniques of the
    scene's cards, the counterpart's role, the lines and the takeaway), "retry" (the judge did not give
    every card the top score, or a problem, and attempts remain; the problems say what the judge found)
    and "failed" (the same on the last attempt).
    """
    slug = _open_scene_slug(data_dir, scene_id, attempt)
    if not storage.raw_ideal_transcript_path(data_dir, slug, scene_id, attempt).is_file():
        logger.debug("accept-ideal of %s attempt %d refused: no judge transcript", scene_id, attempt)
        raise BookError(f"The ideal conversation of attempt {attempt} has not passed its check.")
    card_ids = _card_ids(scene_state.load_key(data_dir, slug, scene_id))
    ideal = jsonstrict.load_object(storage.raw_ideal_path(data_dir, slug, scene_id, attempt))
    grade, problems = _judge_problems(data_dir, slug, scene_id, attempt, card_ids,
                                      _ideal_user_texts(ideal["lines"]))
    if problems:
        return _reject(data_dir, slug, config.CHECK_IDEAL_ACCEPT, scene_id, attempt, problems)
    return _accept(data_dir, slug, scene_id, attempt, ideal, grade)
