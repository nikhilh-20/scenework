"""The steps of a scene: prepare it, start it, show which one is active, end it and finish it.

prepare picks the card and the setting and writes the answer key, but it
prints only ids and paths: the main session plays the other person and must
not see the card. The brief is checked by brief_check.py. A scene prepared
with a focus picks its card among the cards that fit the focus, and the key
holds the user's words so that the scenario writer can build the scene around them.
"""
import logging

from scenework import (checklog, config, difficulty, focus, history, profile, ranking, scene_state, scheduler,
                       storage, transcript)
from scenework.errors import BookError

logger = logging.getLogger(__name__)

_REUSABLE_STATUSES = (config.SCENE_PENDING, config.SCENE_READY)


def _require_book_ready(data_dir, slug):
    """The book is split, the profile is valid and the ranking is current; otherwise a BookError says which is missing."""
    storage.read_book_manifest(data_dir, slug)
    if not profile.is_valid(data_dir):
        raise BookError("The profile is missing or not valid.")
    ranking.require_current(data_dir, slug)


def _require_no_active_scene(data_dir):
    """Only one scene can be played at a time."""
    if storage.active_scene_path(data_dir).is_file():
        raise BookError("A scene is already in progress.")


def practice_card_ids(data_dir, slug):
    """The card ids practice goes through, best first: the primary card of every group in ranking.json.

    Every group counts, also one with relevance 0, so the whole book is practised over time. A
    ranking.json written before that change also has an "active" list; it is ignored (see
    ranking.read_groups).
    """
    return [group["primary"] for group in ranking.read_groups(data_dir, slug)]


def _find_card(data_dir, slug, card_id):
    """The full card with this id, from the book's cards files."""
    for path in storage.card_file_paths(data_dir, slug):
        for card in storage.read_json(path)["cards"]:
            if card["id"] == card_id:
                return card
    raise BookError(f"The card {card_id} is not in the book's cards files.")


def _last_card_id(states):
    """The card of the newest scene that was not abandoned, or None when there is none."""
    kept = [state for state in states if state["status"] != config.SCENE_ABANDONED]
    return kept[-1]["card_id"] if kept else None


def _previous_scene_texts(data_dir, slug, card_id, states):
    """The "scene" text of up to MAX_PREVIOUS_SCENES earlier accepted briefs for this card, newest first."""
    texts = []
    for state in reversed(states):
        if state["card_id"] != card_id or state["status"] not in config.SCENE_BRIEF_ACCEPTED_STATUSES:
            continue
        brief_path = storage.scene_brief_path(data_dir, slug, state["scene_id"])
        if not brief_path.is_file():
            logger.debug("scene %s has no brief file; left out of the earlier scenes", state["scene_id"])
            continue
        texts.append(storage.read_json(brief_path)["scene"])
        if len(texts) == config.MAX_PREVIOUS_SCENES:
            break
    return texts


def _create_scene(data_dir, slug, states, pool, focus_text):
    """Pick a card (from the pool of card ids) and a setting, write the key and the state file, and return the new state.

    focus_text is the user's words for the situation to practise, or None; it goes into the key.
    The card's difficulty is worked out from the book's effective grades now and stored in the state
    file only. It is not written to the key, which the judge reads.
    """
    grades = history.effective_grades(data_dir, slug)
    card_id = scheduler.pick_card(pool, grades, _last_card_id(states))
    setting = scheduler.pick_setting(card_id, history.practised_scenes(data_dir, slug))
    level = difficulty.card_level(grades, card_id)
    scene_id = scene_state.new_scene_id()
    scene_state.write_key(data_dir, slug, scene_id, _find_card(data_dir, slug, card_id), setting,
                          _previous_scene_texts(data_dir, slug, card_id, states), focus_text)
    state = scene_state.create_state(data_dir, slug, scene_id, card_id, setting, level)
    checklog.log_check(data_dir, slug, config.CHECK_SCENE_PREPARED, scene_id=scene_id,
                       card_id=card_id, setting=setting, difficulty=level, focused=focus_text is not None)
    logger.debug("prepared scene %s for card %s in %s at difficulty %s (focused: %s)", scene_id, card_id, setting,
                 level, focus_text is not None)
    return state


def _clear_stale_brief(data_dir, state):
    """A pending scene that already has a brief file (written but not checked) gets a fresh start.

    The file is moved to superseded/ and logged, so the scenario writer can
    write the brief again. Nothing is deleted.
    """
    brief_path = storage.scene_brief_path(data_dir, state["slug"], state["scene_id"])
    checklog.supersede_and_log(data_dir, state["slug"], [brief_path], scene_id=state["scene_id"])


def _abandon(data_dir, state):
    """Give a scene up: its status becomes "abandoned", and the active scene file and the pending
    brief file are removed if they name this scene. Kept files are not touched."""
    scene_state.transition(data_dir, state, config.SCENE_ABANDONED)
    scene_state.clear_active(data_dir, state["scene_id"])
    scene_state.clear_pending_brief(data_dir, state["slug"], state["scene_id"])


def _still_wanted(data_dir, state, pool, focus_text):
    """True if a waiting scene fits this call: its card is in the pool and its key has the same focus."""
    if state["card_id"] not in pool:
        logger.debug("scene %s: card %s is not in the pool of this call", state["scene_id"], state["card_id"])
        return False
    key_focus = scene_state.load_key(data_dir, state["slug"], state["scene_id"])["focus"]
    if key_focus != focus_text:
        logger.debug("scene %s was prepared for another focus", state["scene_id"])
        return False
    return True


def _waiting_states(data_dir, states, pool, focus_text):
    """The scenes of the book that are waiting for a brief or have an unplayed brief, oldest first.

    A waiting scene that does not fit this call is abandoned and left out: its
    card may no longer be in the ranking (or, for a focused call, not among the
    cards that fit the focus), or it was prepared for another focus (or none).
    The scene must not be played for a card or a situation that was not asked for.
    """
    waiting = []
    for state in states:
        if state["status"] not in _REUSABLE_STATUSES:
            continue
        if _still_wanted(data_dir, state, pool, focus_text):
            waiting.append(state)
        else:
            _abandon(data_dir, state)
    return waiting


def _pool_and_focus(data_dir, slug, focused):
    """The card ids this call picks from (best first) and the focus text (None when not focused).

    Without a focus the pool is every card in the ranking. With one, focus.json must
    exist, and the pool is its cards, each of which must still be in the ranking.
    """
    practice_ids = practice_card_ids(data_dir, slug)
    if not focused:
        return practice_ids, None
    saved = focus.load_focus(data_dir, slug)
    if saved is None:
        raise BookError(config.FOCUS_MISSING_MESSAGE)
    if not set(saved["card_ids"]) <= set(practice_ids):
        logger.debug("focus cards %s are not all in the ranking", saved["card_ids"])
        raise BookError(config.FOCUS_OUT_OF_DATE_MESSAGE)
    return saved["card_ids"], saved["focus"]


def _prepare_output(data_dir, state):
    """What prepare prints: the scene id, the absolute paths of the key and the brief, the scene's
    status ("pending": the brief must be written; "ready": the brief is accepted) and its difficulty
    (a level name, or null for a scene made before levels existed). No card text."""
    slug, scene_id = state["slug"], state["scene_id"]
    return {"scene_id": scene_id,
            "key_path": str(storage.scene_key_path(data_dir, slug, scene_id).resolve()),
            "brief_path": str(storage.scene_brief_path(data_dir, slug, scene_id).resolve()),
            "status": state["status"], "difficulty": state["difficulty"]}


def _retire_focus(data_dir, slug, scene_id, focused):
    """Move focus.json out of the way (logged): a used focus has served its one scene, and a focus that
    this call did not ask for must not be picked up by a later call."""
    reason = "the focus was used for the scene" if focused else "the focus was not asked for"
    focus.supersede_focus(data_dir, slug, scene_id=scene_id, reason=reason)


def _make_or_reuse_scene(data_dir, slug, pool, focus_text):
    """The scene prepare works on: the newest waiting scene that fits this call, or a new one.

    A reused "pending" scene gets a fresh start for its brief file.
    """
    states = scene_state.list_states(data_dir, slug)
    waiting = _waiting_states(data_dir, states, pool, focus_text)
    if not waiting:
        return _create_scene(data_dir, slug, states, pool, focus_text)
    state = waiting[-1]
    if state["status"] == config.SCENE_PENDING:
        _clear_stale_brief(data_dir, state)
    return state


def prepare_scene(data_dir, slug, focused=False):
    """Prepare the next scene of the book and return its id, the paths of its key and brief, its status and its difficulty.

    The book needs a valid profile and a current ranking, and no other scene
    may be active. With focused=True the card is picked among the cards of
    focus.json, which must exist; otherwise among every card of the ranking.
    A scene of this book that is still waiting for its brief, or whose brief
    is accepted but not played, is reused instead of making a new one, if its
    card is in this call's pool and its key has this call's focus (otherwise it
    is abandoned). A reused "ready" scene is left as it is (status "ready":
    no new brief is needed). A new or reused "pending" scene gets
    pending_brief.json, which lets the scenario writer write its brief.
    The scene's difficulty is worked out from the grades when the scene is
    created and kept in its state file, so a reused scene keeps its level.
    One focus serves one scene: afterwards focus.json is moved to superseded/,
    and a focus.json left over from an earlier request is moved away too when
    this call is not focused.
    """
    _require_book_ready(data_dir, slug)
    _require_no_active_scene(data_dir)
    pool, focus_text = _pool_and_focus(data_dir, slug, focused)
    if not pool:
        raise BookError(config.NO_TECHNIQUES_MESSAGE)
    state = _make_or_reuse_scene(data_dir, slug, pool, focus_text)
    output = _prepare_output(data_dir, state)
    if state["status"] == config.SCENE_PENDING:
        scene_state.write_pending_brief(data_dir, state["scene_id"], output["brief_path"])
    _retire_focus(data_dir, slug, state["scene_id"], focused)
    return output


def public_brief(brief):
    """The brief as the roleplay partner sees it: without profile_basis."""
    return {field: value for field, value in brief.items() if field != config.BRIEF_PROFILE_BASIS}


def start_scene(data_dir, scene_id):
    """Start a ready scene: write the transcript (its first line is the partner's opening line, turn 0)
    and the active scene file, and return the brief.

    The active scene file is written before the status becomes "playing", so
    a failure in between never leaves a "playing" scene that has no active
    scene file. The brief is returned without profile_basis, which says which
    part of the user's profile the scene was built on and is not for the partner.
    """
    slug = storage.find_scene_book(data_dir, scene_id)
    state = scene_state.load_state(data_dir, slug, scene_id)
    if state["status"] != config.SCENE_READY:
        raise BookError(f"The scene {scene_id} is {state['status']}, not ready to start.")
    _require_no_active_scene(data_dir)
    brief = storage.read_json(storage.scene_brief_path(data_dir, slug, scene_id))
    storage.write_text_atomic(storage.scene_transcript_path(data_dir, slug, scene_id), "")
    transcript.append_line(data_dir, slug, scene_id, config.SPEAKER_PARTNER, 0, brief["opening_line"])
    scene_state.write_active(data_dir, scene_id, slug, scene_state.current_session_id())
    scene_state.transition(data_dir, state, config.SCENE_PLAYING)
    return {"brief": public_brief(brief)}


def abandon_scene(data_dir, scene_id):
    """Abandon a scene that is pending, ready, playing or ended, for example one that got stuck.

    Its active scene file and pending brief file are removed if they name
    this scene. A finished or abandoned scene cannot be abandoned.
    """
    slug = storage.find_scene_book(data_dir, scene_id)
    state = scene_state.load_state(data_dir, slug, scene_id)
    _abandon(data_dir, state)
    return {"scene_id": scene_id, "status": state["status"]}


def scene_status(data_dir):
    """The active scene file, or {"active": null} when no scene is active.

    The /practice skill runs this first. The session that runs it becomes the owner of the active
    scene, so a scene that was left open when Claude Code closed can be played on in the new session.
    Only the recording and the voice follow the owner. The guards apply to every session during a scene.
    """
    active = scene_state.claim_active(data_dir, scene_state.current_session_id())
    return active if active is not None else {"active": None}


# --- During and after the roleplay -----------------------------------------

def advance_turn(data_dir, active):
    """Count one more user turn in the active scene file and return the new turn number."""
    turn = active["turn"] + 1
    scene_state.save_active(data_dir, {**active, "turn": turn})
    return turn


def end_scene(data_dir, active, end_reason):
    """End the scene that is being played: the active scene file and the state file both say "ended".

    The active scene file is written first. If the second write failed, the
    hooks would still see an ended scene and tell the model to finish it,
    instead of counting more turns in a scene that is over.
    """
    if end_reason not in config.END_REASONS:
        raise BookError(f"Unknown end reason: {end_reason!r}.")
    state = scene_state.load_state(data_dir, active["slug"], active["scene_id"])
    scene_state.save_active(data_dir, {**active, "status": config.SCENE_ENDED, "end_reason": end_reason})
    scene_state.transition(data_dir, state, config.SCENE_ENDED)
    logger.debug("scene %s ended: %s", active["scene_id"], end_reason)


def finish_scene(data_dir, scene_id):
    """Finish a scene that has ended and return the paths of its key, brief, transcript and grade.

    The scene must be the one named in active_scene.json, and the hooks must
    have ended it. Only then does the main session get the paths: during the
    scene it must not know where the answer key is. The scene's status becomes
    "finished" and active_scene.json is removed. The grade file does not exist
    yet: the judge's grade is saved there once it is accepted, and the ideal
    conversation writer reads it.
    """
    slug = storage.find_scene_book(data_dir, scene_id)
    active = scene_state.read_active(data_dir)
    if active is None or active["scene_id"] != scene_id:
        raise BookError(f"The scene {scene_id} is not the scene in progress.")
    if active["status"] != config.SCENE_ENDED:
        raise BookError(f"The scene {scene_id} is still being played.")
    scene_state.transition(data_dir, scene_state.load_state(data_dir, slug, scene_id), config.SCENE_FINISHED)
    scene_state.clear_active(data_dir, scene_id)
    return {"scene_id": scene_id, "end_reason": active["end_reason"],
            "key_path": str(storage.scene_key_path(data_dir, slug, scene_id).resolve()),
            "brief_path": str(storage.scene_brief_path(data_dir, slug, scene_id).resolve()),
            "transcript_path": str(storage.scene_transcript_path(data_dir, slug, scene_id).resolve()),
            "grade_path": str(storage.scene_grade_path(data_dir, slug, scene_id).resolve())}
