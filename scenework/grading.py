"""Grades a finished scene, lets the user overrule or undo a grade, and summarises practice per card.

The judge's reply is saved by a hook to raw/grade-<scene id>-aK.json. grade_scene
checks it: the fields, and that every line the judge quotes is in one of the
user's lines in the transcript. A reply that fails is never repaired; the judge
is asked again, and after MAX_JUDGE_ATTEMPTS the scene is logged as ungraded.
All of these commands print grades and techniques, so they refuse to run while
a scene is in play.
"""
import logging
import statistics

from scenework import (checklog, config, grade_schema, history, jsonstrict, practice_pool, ranking, scene_state,
                       storage, transcript)
from scenework.errors import BookError, SchemaError

logger = logging.getLogger(__name__)


def require_no_scene(data_dir):
    """The main session plays the partner during a scene and must not see techniques or grades.

    The ideal conversation commands (ideal.py) use this too.
    """
    if scene_state.scene_in_play(data_dir):
        raise BookError(config.NOT_DURING_SCENE_MESSAGE)


def check_attempt(attempt, maximum=config.MAX_JUDGE_ATTEMPTS):
    """The attempt number must be from 1 to the maximum (the judge's by default; ideal.py passes its own)."""
    if not 1 <= attempt <= maximum:
        raise BookError(f"The attempt number must be from 1 to {maximum}.")


def _require_gradable(data_dir, slug, state):
    """The scene must be finished and must not have a grade or a history record yet.

    A scene that was graded, ungraded or undone is never graded again, so a
    grade file and the history can never be written twice for one scene.
    """
    if state["status"] != config.SCENE_FINISHED:
        raise BookError(f"The scene {state['scene_id']} is {state['status']}, not finished.")
    already = storage.scene_grade_path(data_dir, slug, state["scene_id"]).exists() or any(
        record["scene_id"] == state["scene_id"] for record in history.read_records(data_dir, slug))
    if already:
        raise BookError(f"The scene {state['scene_id']} was already graded.")


def _quoted_lines(grade):
    """The user_line of every evidence item that has a text one, for logging."""
    evidence = grade.get("evidence")
    items = evidence if isinstance(evidence, list) else []
    return [item["user_line"] for item in items if isinstance(item, dict) and isinstance(item.get("user_line"), str)]


def log_quote_checks(data_dir, slug, scene_id, attempt, grade, user_texts, **context):
    """One checks.jsonl record per quoted line: whether it was found in a line the user said.

    context adds fields to every record (ideal.py adds ideal=True, so a quote
    check of an ideal conversation is not mixed up with one of the real scene).
    """
    for user_line in _quoted_lines(grade):
        found = not grade_schema.line_problems(user_line, "user_line", user_texts)
        checklog.log_check(data_dir, slug, config.CHECK_GRADE_QUOTE, scene_id=scene_id, attempt=attempt,
                           user_line=user_line, passed=found, **context)


def _load_problems(data_dir, slug, scene_id, attempt, card_id, user_texts):
    """(the judge's reply or None, its problems). A missing, empty or unclean file gives problems and no reply."""
    try:
        grade = jsonstrict.load_object(storage.raw_grade_path(data_dir, slug, scene_id, attempt))
    except SchemaError as error:
        return None, error.problems
    log_quote_checks(data_dir, slug, scene_id, attempt, grade, user_texts)
    return grade, grade_schema.grade_problems(grade, scene_id, card_id, user_texts)


def _log_result(data_dir, slug, scene_id, attempt, status, score, problems):
    """Append the result of this attempt to the book's checks.jsonl."""
    checklog.log_check(data_dir, slug, config.CHECK_GRADE_RESULT, scene_id=scene_id, attempt=attempt,
                       status=status, score=score, problems=problems)


def _accept(data_dir, state, attempt, grade, technique):
    """The grade is good: record it in the history, save it, and return what the user is shown.

    The history is written first: it can refuse the record, and a refused
    record must not leave a grade file behind (a scene with a grade file is
    never graded again).
    """
    slug, scene_id = state["slug"], state["scene_id"]
    history.append_record(data_dir, slug, config.HISTORY_GRADE, {
        "scene_id": scene_id, "card_id": grade["card_id"], "setting": state["setting"], "score": grade["score"]})
    storage.write_json_atomic(storage.scene_grade_path(data_dir, slug, scene_id),
                              {**grade, "graded_at": storage.utc_now_iso()})
    _log_result(data_dir, slug, scene_id, attempt, config.STATUS_OK, grade["score"], [])
    shown = {field: grade[field] for field in sorted(config.GRADE_KEYS - {"scene_id", "card_id"})}
    return {"status": config.STATUS_OK, "technique": technique, **shown}


def _reject(data_dir, state, attempt, problems):
    """The grade is bad: ask for a retry, or on the last attempt record the scene as ungraded."""
    slug, scene_id = state["slug"], state["scene_id"]
    if attempt < config.MAX_JUDGE_ATTEMPTS:
        status = config.STATUS_RETRY
    else:
        status = config.STATUS_FAILED
        history.append_record(data_dir, slug, config.HISTORY_UNGRADED, {
            "scene_id": scene_id, "card_id": state["card_id"], "setting": state["setting"]})
    _log_result(data_dir, slug, scene_id, attempt, status, None, problems)
    return {"status": status, "problems": problems}


def grade_scene(data_dir, scene_id, attempt):
    """Check raw/grade-<scene id>-aK.json and record the grade.

    Statuses: "ok" (grade saved and in the history; the result has the technique,
    the score and the judge's notes), "retry" (a problem and attempts remain)
    and "failed" (a problem on the last attempt; the scene is logged as ungraded).
    """
    require_no_scene(data_dir)
    check_attempt(attempt)
    slug = storage.find_scene_book(data_dir, scene_id)
    state = scene_state.load_state(data_dir, slug, scene_id)
    _require_gradable(data_dir, slug, state)
    card = scene_state.load_key(data_dir, slug, scene_id)["card"]
    user_texts = transcript.user_texts(transcript.read_lines(data_dir, slug, scene_id))
    grade, problems = _load_problems(data_dir, slug, scene_id, attempt, card["id"], user_texts)
    if problems:
        return _reject(data_dir, state, attempt, problems)
    return _accept(data_dir, state, attempt, grade, card["technique"])


def _require_graded_scene(data_dir, scene_id):
    """The slug of a scene that has a grade (or was logged as ungraded) that still counts. Otherwise a BookError."""
    slug = storage.find_scene_book(data_dir, scene_id)
    if scene_id not in {entry["scene_id"] for entry in history.practised_scenes(data_dir, slug)}:
        raise BookError(f"The scene {scene_id} has no grade.")
    return slug


def overrule_grade(data_dir, scene_id, score):
    """Replace the score of a graded scene with the user's own score. The grade file is kept as it is."""
    require_no_scene(data_dir)
    slug = _require_graded_scene(data_dir, scene_id)
    history.append_record(data_dir, slug, config.HISTORY_OVERRULE, {"scene_id": scene_id, "score": score})
    return {"status": config.STATUS_OVERRULED, "scene_id": scene_id, "score": score}


def undo_grade(data_dir, scene_id):
    """Make a scene's grade stop counting. The grade file and the history keep it."""
    require_no_scene(data_dir)
    slug = _require_graded_scene(data_dir, scene_id)
    history.append_record(data_dir, slug, config.HISTORY_UNDO, {"scene_id": scene_id})
    return {"status": config.STATUS_UNDONE, "scene_id": scene_id}


def _card_summary(card_id, technique, scores):
    """How one card has gone: how often it was practised, its last score and the mean of its latest scores."""
    recent = scores[-config.RECENT_GRADES:]
    return {"card_id": card_id, "technique": technique, "times_practised": len(scores),
            "last_score": scores[-1] if scores else None,
            "mean_recent": round(statistics.mean(recent), config.SUMMARY_SCORE_DIGITS) if recent else None}


def practice_summary(data_dir, slug):
    """For each card in the practice order (best first), how its practice has gone (effective grades only)."""
    require_no_scene(data_dir)
    storage.read_book_manifest(data_dir, slug)
    if not storage.ranking_path(data_dir, slug).is_file():
        raise BookError("The ranking for this book is missing.")
    techniques = ranking.card_techniques(data_dir, slug)
    scores = {}
    for grade in history.effective_grades(data_dir, slug):
        scores.setdefault(grade["card_id"], []).append(grade["score"])
    cards = [_card_summary(card_id, techniques[card_id], scores.get(card_id, []))
             for card_id in practice_pool.practice_card_ids(data_dir, slug)]
    return {"book": slug, "cards": cards}
