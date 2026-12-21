"""The steps of a scene: prepare it, start it, show which one is active, end it and finish it.

prepare picks the card and the setting across every book that is ready for practice and writes
the answer key, but it prints only ids and paths: the main session plays the other person and
must not see the card. The scene is stored in the folder of the card's own book. The brief is
checked by brief_check.py. A scene prepared with a focus picks its card among the cards that fit
the focus, and the key holds the user's words so that the scenario writer can build the scene
around them. An unfocused scene may practise a second, related card together with the main card (pairing.py).
"""
import logging

from scenework import (book_status, checklog, config, difficulty, focus, history, pairing, practice_pool,
                       scene_state, scheduler, storage, transcript)
from scenework.errors import BookError

logger = logging.getLogger(__name__)

_REUSABLE_STATUSES = (config.SCENE_PENDING, config.SCENE_READY)


def _require_no_active_scene(data_dir):
    """Only one scene can be played at a time."""
    if storage.active_scene_path(data_dir).is_file():
        raise BookError("A scene is already in progress.")


def _find_card(data_dir, slug, card_id):
    """The full card with this id, from the book's cards files."""
    for path in storage.card_file_paths(data_dir, slug):
        for card in storage.read_json(path)["cards"]:
            if card["id"] == card_id:
                return card
    raise BookError(f"The card {card_id} is not in the book's cards files.")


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


def _second_card(data_dir, slug, card_id, ranked_pool, grades, practised):
    """The card that a pair scene practises together with the main card (a (slug, card_id) pair), or None.

    The ranking group of the main card lists its related cards; pairing.py applies the rules.
    """
    related = practice_pool.related_primaries(data_dir, slug, card_id)
    return pairing.choose_second_card((slug, card_id), related, ranked_pool, grades, practised)


def _scene_level(data_dir, slug, card_ids):
    """The difficulty of a scene: the lowest level among its cards, each worked out from the book's effective grades."""
    grades = history.effective_grades(data_dir, slug)
    return difficulty.easiest_level([difficulty.card_level(grades, card_id) for card_id in card_ids])


def _create_scene(data_dir, ready, states_by_slug, pool, focus_texts):
    """Pick a main card (a (slug, card_id) pair from the pool), maybe a second related card, and a setting
    across the ready books, write the key and the state file in the main card's own book, and return the new state.

    focus_texts maps a slug to the user's words for the situation to practise (a book without a focus
    is missing); the main card's book decides which text goes into the key, or None. The scheduler sees the
    grades, the practised scenes and the last card of every ready book. A scene asked for by a focus
    always has one card; any other scene may get a second card (see pairing.py). The scene's difficulty
    is worked out from its book's effective grades now (the lowest level of its cards) and stored in the
    state file only. It is not written to the key, which the judge reads. The state file names the main card.
    """
    grades = practice_pool.merged_grades(data_dir, ready)
    practised = practice_pool.merged_practised(data_dir, ready)
    slug, card_id = scheduler.pick_card(pool, grades, practice_pool.last_card(states_by_slug))
    setting = scheduler.pick_setting((slug, card_id), practised)
    second = None if focus_texts else _second_card(data_dir, slug, card_id, pool, grades, practised)
    card_ids = [card_id] if second is None else [card_id, second[1]]
    level = _scene_level(data_dir, slug, card_ids)
    focus_text = focus_texts.get(slug)
    scene_id = scene_state.new_scene_id()
    scene_state.write_key(data_dir, slug, scene_id, [_find_card(data_dir, slug, each) for each in card_ids], setting,
                          _previous_scene_texts(data_dir, slug, card_id, states_by_slug[slug]), focus_text)
    state = scene_state.create_state(data_dir, slug, scene_id, card_id, setting, level)
    checklog.log_check(data_dir, slug, config.CHECK_SCENE_PREPARED, scene_id=scene_id,
                       card_id=card_id, card_ids=card_ids, setting=setting, difficulty=level,
                       focused=focus_text is not None)
    logger.debug("prepared scene %s for cards %s of %s in %s at difficulty %s (focused: %s)", scene_id, card_ids,
                 slug, setting, level, focus_text is not None)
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


def _still_wanted(data_dir, state, pool, focus_texts):
    """True if a waiting scene fits this call: every card of its key is in the pool and its key has the focus
    text of its book."""
    key = scene_state.load_key(data_dir, state["slug"], state["scene_id"])
    missing = [card["id"] for card in key["cards"] if (state["slug"], card["id"]) not in pool]
    if missing:
        logger.debug("scene %s: cards %s of %s are not in the pool of this call", state["scene_id"], missing,
                     state["slug"])
        return False
    if key["focus"] != focus_texts.get(state["slug"]):
        logger.debug("scene %s was prepared for another focus", state["scene_id"])
        return False
    return True


def _waiting_states(data_dir, states_by_slug, pool, focus_texts):
    """The scenes of the ready books that are waiting for a brief or have an unplayed brief, oldest first.

    A waiting scene that does not fit this call is abandoned and left out: its
    card may no longer be in the ranking (or, for a focused call, not among the
    cards that fit the focus), or it was prepared for another focus (or none).
    The scene must not be played for a card or a situation that was not asked for.
    A book that is not ready is not in states_by_slug, so its waiting scenes are left alone.
    """
    waiting = []
    for states in states_by_slug.values():
        for state in states:
            if state["status"] not in _REUSABLE_STATUSES:
                continue
            if _still_wanted(data_dir, state, pool, focus_texts):
                waiting.append(state)
            else:
                _abandon(data_dir, state)
    return sorted(waiting, key=lambda state: state["created"])


def _focus_of_each_book(data_dir, ready, pools):
    """focus.json of every ready book that has one, as {slug: {"focus": text, "card_ids": [...]}}.

    pools maps each ready slug to the card ids of its ranking. Every card of a focus must still be
    in the ranking of its book; otherwise the focus is out of date.
    """
    saved = {}
    for slug in ready:
        found = focus.load_focus(data_dir, slug)
        if found is None:
            continue
        if not set(found["card_ids"]) <= set(pools[slug]):
            logger.debug("focus cards %s of %s are not all in the ranking", found["card_ids"], slug)
            raise BookError(config.FOCUS_OUT_OF_DATE_MESSAGE)
        saved[slug] = found
    return saved


def _pool_and_focus(data_dir, ready, focused):
    """The (slug, card_id) pairs this call picks from (best first) and the focus text of each book (a dict).

    Without a focus the pool is every card in the ranking of every ready book, and the dict is
    empty. With one, at least one ready book must have a focus.json; the pool is the union of
    their cards in the order of all books together, and the dict holds the focus text of each of
    those books.
    """
    if not focused:
        return practice_pool.merged_pool(data_dir, ready), {}
    pools = {slug: practice_pool.practice_card_ids(data_dir, slug) for slug in ready}
    saved = _focus_of_each_book(data_dir, ready, pools)
    if not saved:
        raise BookError(config.FOCUS_MISSING_MESSAGE)
    allowed = {slug: set(found["card_ids"]) for slug, found in saved.items()}
    return (practice_pool.merged_pool(data_dir, ready, allowed),
            {slug: found["focus"] for slug, found in saved.items()})


def _prepare_output(data_dir, state, not_ready):
    """What prepare prints: the scene id, the book it belongs to, the absolute paths of the key and the
    brief, the scene's status ("pending": the brief must be written; "ready": the brief is accepted) and
    its difficulty (a level name, or null for a scene made before levels existed), and the books that
    are not ready for practice. No card text."""
    slug, scene_id = state["slug"], state["scene_id"]
    return {"scene_id": scene_id, "book": slug,
            "key_path": str(storage.scene_key_path(data_dir, slug, scene_id).resolve()),
            "brief_path": str(storage.scene_brief_path(data_dir, slug, scene_id).resolve()),
            "status": state["status"], "difficulty": state["difficulty"], "not_ready": not_ready}


def _retire_focus(data_dir, scene_id, focused):
    """Move focus.json of every book out of the way (logged): a used focus has served its one scene,
    and a focus that this call did not ask for must not be picked up by a later call."""
    reason = "the focus was used for the scene" if focused else "the focus was not asked for"
    for book in book_status.list_books(data_dir)["books"]:
        focus.supersede_focus(data_dir, book["slug"], scene_id=scene_id, reason=reason)


def _make_or_reuse_scene(data_dir, ready, pool, focus_texts):
    """The scene prepare works on: the newest waiting scene that fits this call, or a new one.

    A reused "pending" scene gets a fresh start for its brief file.
    """
    states_by_slug = practice_pool.read_all_states(data_dir, ready)
    waiting = _waiting_states(data_dir, states_by_slug, pool, focus_texts)
    if not waiting:
        return _create_scene(data_dir, ready, states_by_slug, pool, focus_texts)
    state = waiting[-1]
    if state["status"] == config.SCENE_PENDING:
        _clear_stale_brief(data_dir, state)
    return state


def prepare_scene(data_dir, focused=False):
    """Prepare the next scene across every ready book and return its id, its book, the paths of its key and
    brief, its status, its difficulty and the books that are not ready.

    A book is ready when it is split, the profile is valid and its ranking is current
    (book_status.ready_books); the others are left out and named in "not_ready". With no ready book
    this is a BookError. No other scene may be active. With focused=True the card is picked among
    the cards of the focus.json files of the ready books (at least one must exist); otherwise
    among every card of the ranking of every ready book. The cards of all books are in one order
    (practice_pool.merged_pool).
    A scene that is still waiting for its brief, or whose brief is accepted but not played, is
    reused instead of making a new one, if every card of its key is in this call's pool and its key has the
    focus of its book for this call (otherwise it is abandoned). A reused "ready" scene is left as
    it is (status "ready": no new brief is needed). A new or reused "pending" scene gets
    pending_brief.json, which lets the scenario writer write its brief.
    The scene's difficulty is worked out from the grades when the scene is
    created and kept in its state file, so a reused scene keeps its level.
    One focus serves one scene: afterwards every focus.json is moved to superseded/, and a
    focus.json left over from an earlier request is moved away too when this call is not focused.
    """
    readiness = book_status.ready_books(data_dir)
    ready = readiness["ready"]
    if not ready:
        logger.debug("prepare: no book is ready (not ready: %s)", readiness["not_ready"])
        raise BookError(config.NO_BOOK_READY_MESSAGE)
    _require_no_active_scene(data_dir)
    pool, focus_texts = _pool_and_focus(data_dir, ready, focused)
    if not pool:
        raise BookError(config.NO_TECHNIQUES_MESSAGE)
    state = _make_or_reuse_scene(data_dir, ready, pool, focus_texts)
    output = _prepare_output(data_dir, state, readiness["not_ready"])
    if state["status"] == config.SCENE_PENDING:
        scene_state.write_pending_brief(data_dir, state["scene_id"], output["brief_path"])
    _retire_focus(data_dir, state["scene_id"], focused)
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
