"""Checks the brief that the scenario writer wrote, and moves the scene on or asks for a rewrite.

A brief that fails is moved to the book's raw/ folder, never deleted. The
problems sent back to the writer never contain the technique name or the
quote, because the writer already knows them and the messages are also shown
to the main session, which plays the other person.
"""
import logging

from scenework import brief_schema, checklog, config, jsonstrict, profile, scene_state, storage
from scenework.errors import BookError, SchemaError

logger = logging.getLogger(__name__)


def _load_brief_problems(brief_path, scene_id, cards, profile_values):
    """The problems of the brief file: it is missing, it is not clean JSON, or it breaks a brief rule."""
    if not brief_path.is_file():
        return [config.BRIEF_MISSING_PROBLEM]
    try:
        brief = jsonstrict.load_object(brief_path)
    except SchemaError as error:
        return error.problems
    return brief_schema.brief_problems(brief, scene_id, cards, profile_values)


def _withhold_card_text(problems, cards):
    """Replace any problem message that contains the technique name or the quote of any card of the scene
    with a fixed message."""
    return [config.BRIEF_WITHHELD_PROBLEM if brief_schema.gives_away_any_card(problem, cards) else problem
            for problem in problems]


def _log_result(data_dir, state, attempt, status, problems):
    """Append the result of this check to the book's checks.jsonl."""
    checklog.log_check(data_dir, state["slug"], config.CHECK_BRIEF_RESULT, scene_id=state["scene_id"],
                       attempt=attempt, status=status, problems=problems)


def _accept(data_dir, state, attempt):
    """The brief is good: the scene becomes ready and the writer's permission to write ends."""
    _log_result(data_dir, state, attempt, config.STATUS_OK, [])
    scene_state.transition(data_dir, state, config.SCENE_READY)
    scene_state.clear_pending_brief(data_dir, state["slug"], state["scene_id"])
    return {"status": config.STATUS_OK}


def _keep_rejected_brief(data_dir, state, brief_path, attempt):
    """Move a brief that failed to raw/brief-<scene id>-aK.json, where K is this attempt's number."""
    if brief_path.is_file():
        storage.move_file(brief_path, storage.raw_brief_path(data_dir, state["slug"], state["scene_id"], attempt))


def _reject(data_dir, state, brief_path, attempt, problems):
    """The brief is bad: keep it, count the attempt, and ask for a retry or give the scene up."""
    _keep_rejected_brief(data_dir, state, brief_path, attempt)
    state["brief_attempts"] = attempt
    if attempt < config.MAX_BRIEF_ATTEMPTS:
        status = config.STATUS_RETRY
        scene_state.save_state(data_dir, state)
    else:
        status = config.STATUS_FAILED
        scene_state.transition(data_dir, state, config.SCENE_ABANDONED)
        scene_state.clear_pending_brief(data_dir, state["slug"], state["scene_id"])
    _log_result(data_dir, state, attempt, status, problems)
    return {"status": status, "problems": problems}


def check_brief(data_dir, scene_id):
    """Check scenes/<scene id>.brief.json and move the scene on.

    Statuses: "ok" (the scene is ready), "retry" (a problem and attempts
    remain; pending_brief.json stays so the writer can write again) and
    "failed" (a problem on the last attempt; the scene is abandoned).
    """
    slug = storage.find_scene_book(data_dir, scene_id)
    state = scene_state.load_state(data_dir, slug, scene_id)
    if state["status"] != config.SCENE_PENDING:
        raise BookError(f"The scene {scene_id} is not waiting for a brief.")
    cards = scene_state.load_key(data_dir, slug, scene_id)["cards"]
    profile_values = profile.profile_text_values(data_dir)
    brief_path = storage.scene_brief_path(data_dir, slug, scene_id)
    attempt = state["brief_attempts"] + 1
    problems = _withhold_card_text(_load_brief_problems(brief_path, scene_id, cards, profile_values), cards)
    if not problems:
        return _accept(data_dir, state, attempt)
    return _reject(data_dir, state, brief_path, attempt, problems)
