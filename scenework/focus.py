"""Checks the focus matcher's reply and keeps focus.json, the cards for the situation the user asked to practise.

The user's words travel only inside the matcher's reply file (raw/focus-aK.json), never on a
command line. check_focus validates the reply, maps each card id to the primary card of its
ranking group, puts the cards in practice order and writes focus.json. One focus serves one
scene: prepare_scene moves focus.json to superseded/ once the scene is made. A file that a
newer run replaces is moved there, never deleted. None of the commands prints a card id or a
technique, because the main session that runs them plays the other person afterwards.
"""
import logging

from scenework import checklog, config, focus_schema, jsonstrict, ranking, scene_state, storage
from scenework.errors import BookError, SchemaError

logger = logging.getLogger(__name__)


def _result(status, attempt, matched, problems):
    """The result dict that the command prints and the skill reads: counts only, no card ids."""
    return {"status": status, "attempt": attempt, "matched": matched, "problems": problems}


def _require_no_scene(data_dir):
    """The main session plays the partner during a scene and must not run focus commands."""
    if scene_state.scene_in_play(data_dir):
        raise BookError(config.NOT_DURING_SCENE_MESSAGE)


def _check_attempt(attempt):
    """The attempt number must be from 1 to MAX_FOCUS_ATTEMPTS."""
    if not 1 <= attempt <= config.MAX_FOCUS_ATTEMPTS:
        raise BookError(f"The attempt number must be from 1 to {config.MAX_FOCUS_ATTEMPTS}.")


def supersede_focus(data_dir, slug, attempt=None, **context):
    """Move focus.json to superseded/ and log the move. Returns how many files moved (0 or 1)."""
    return checklog.supersede_and_log(data_dir, slug, [storage.focus_path(data_dir, slug)],
                                      attempt=attempt, **context)


def _primary_of_each_card(groups):
    """Map every card id of the ranking (primary or duplicate) to the primary card of its group."""
    return {card_id: group["primary"] for group in groups
            for card_id in [group["primary"], *group["duplicates"]]}


def _practice_order(card_ids, groups):
    """The primaries of the groups that hold these cards, each once, in the ranking's order (best first)."""
    primary_of = _primary_of_each_card(groups)
    wanted = {primary_of[card_id] for card_id in card_ids}
    return [group["primary"] for group in groups if group["primary"] in wanted]


def _accept(data_dir, slug, attempt, focus_text, primaries):
    """Write focus.json from a valid reply that matched at least one card, superseding an earlier one."""
    supersede_focus(data_dir, slug, attempt)
    storage.write_json_atomic(storage.focus_path(data_dir, slug), {
        "schema_version": config.SCHEMA_VERSION, "focus": focus_text, "card_ids": primaries})
    checklog.log_check(data_dir, slug, config.CHECK_FOCUS_RESULT, attempt=attempt, status=config.STATUS_ACCEPTED,
                       focus=focus_text, card_ids=primaries, problems=[])
    logger.debug("focus attempt %d accepted: %d cards", attempt, len(primaries))
    return _result(config.STATUS_ACCEPTED, attempt, len(primaries), [])


def _no_match(data_dir, slug, attempt, focus_text):
    """A valid reply with no cards: no technique of the book fits. No focus.json is left behind."""
    supersede_focus(data_dir, slug, attempt)
    checklog.log_check(data_dir, slug, config.CHECK_FOCUS_RESULT, attempt=attempt, status=config.STATUS_NO_MATCH,
                       focus=focus_text, card_ids=[], problems=[])
    logger.debug("focus attempt %d: no card fits", attempt)
    return _result(config.STATUS_NO_MATCH, attempt, 0, [])


def _reject(data_dir, slug, attempt, error):
    """A reply that breaks the rules is never repaired: retry while attempts remain, else fail.

    Each problem is logged on its own record, and an earlier focus.json is
    superseded so that no focus from an earlier run stays in force.
    """
    for problem in error.problems:
        checklog.log_check(data_dir, slug, config.CHECK_FOCUS_PROBLEM, attempt=attempt, problem=problem)
    status = config.STATUS_FAILED if attempt >= config.MAX_FOCUS_ATTEMPTS else config.STATUS_RETRY
    supersede_focus(data_dir, slug, attempt)
    checklog.log_check(data_dir, slug, config.CHECK_FOCUS_RESULT, attempt=attempt, status=status,
                       focus=None, card_ids=[], problems=error.problems)
    logger.debug("focus attempt %d: %s, %d problems", attempt, status, len(error.problems))
    return _result(status, attempt, 0, error.problems)


def check_focus(data_dir, slug, attempt):
    """Check raw/focus-aK.json and, if it is valid and names cards, write focus.json.

    Statuses: "accepted" (focus.json written), "no_match" (a valid reply that names
    no card), "retry" (a problem, attempts remain) and "failed" (a problem on the
    last attempt). Only "accepted" leaves a focus.json. The ranking must be
    current. A call while a scene is in play is a BookError.
    """
    _require_no_scene(data_dir)
    _check_attempt(attempt)
    storage.read_book_manifest(data_dir, slug)
    ranking.require_current(data_dir, slug)
    known_ids = set(ranking.card_techniques(data_dir, slug))
    try:
        reply = jsonstrict.load_object(storage.raw_focus_path(data_dir, slug, attempt))
        focus_text, card_ids = focus_schema.validate_focus(reply, known_ids)
    except SchemaError as error:
        return _reject(data_dir, slug, attempt, error)
    if not card_ids:
        return _no_match(data_dir, slug, attempt, focus_text)
    primaries = _practice_order(card_ids, ranking.read_groups(data_dir, slug))
    return _accept(data_dir, slug, attempt, focus_text, primaries)


def reset_focus(data_dir, slug):
    """Start the focus afresh: supersede focus.json and every matcher reply file.

    The matcher's replies are written to files that never overwrite, so earlier
    reply files must be moved out of the way, or the next run could not start at attempt 1.
    """
    _require_no_scene(data_dir)
    storage.read_book_manifest(data_dir, slug)
    paths = [storage.focus_path(data_dir, slug), *storage.raw_focus_paths(data_dir, slug)]
    moved = checklog.supersede_and_log(data_dir, slug, paths, attempt=None)
    logger.debug("focus of %s reset: %d files superseded", slug, moved)
    return {"status": config.STATUS_RESET, "superseded": moved}


def load_focus(data_dir, slug):
    """focus.json as {"focus": text, "card_ids": [...]}, or None when there is no focus file.

    The file must have exactly FOCUS_FILE_KEYS, a non-empty text and a non-empty list
    of strings. Anything else is a BookError.
    """
    path = storage.focus_path(data_dir, slug)
    if not path.is_file():
        return None
    saved = storage.read_json(path)
    ids = saved.get("card_ids") if isinstance(saved, dict) else None
    text = saved.get("focus") if isinstance(saved, dict) else None
    valid = (isinstance(saved, dict) and set(saved) == set(config.FOCUS_FILE_KEYS)
             and isinstance(text, str) and text.strip() and isinstance(ids, list) and ids
             and all(isinstance(card_id, str) for card_id in ids))
    if not valid:
        logger.debug("focus file %s has unexpected content", path)
        raise BookError(f"A saved file is damaged: {path}.")
    return {"focus": text, "card_ids": ids}
