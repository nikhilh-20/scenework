"""Files that hold the state of scenes: the scene's state file, its answer key, the active scene
and the pending brief. This module only reads, writes and checks them; the steps live in scenes.py."""
import logging
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path

from scenework import checklog, config, storage
from scenework.errors import BookError

logger = logging.getLogger(__name__)

# The only allowed status changes: current status -> statuses it may become.
# Every status change goes through transition(), which reads this table.
# A scene that is not finished or abandoned can be abandoned, so a scene that
# got stuck can always be given up (the "scene abandon" command).
TRANSITIONS = {
    config.SCENE_PENDING: {config.SCENE_READY, config.SCENE_ABANDONED},
    config.SCENE_READY: {config.SCENE_PLAYING, config.SCENE_ABANDONED},
    config.SCENE_PLAYING: {config.SCENE_ENDED, config.SCENE_ABANDONED},
    config.SCENE_ENDED: {config.SCENE_FINISHED, config.SCENE_ABANDONED},
    config.SCENE_FINISHED: set(),
    config.SCENE_ABANDONED: set(),
}


def new_scene_id():
    """A new scene id: s, the UTC date and time, and four random hex characters.

    The time part makes ids sort oldest first. The random part keeps two
    scenes made in the same second apart.
    """
    stamp = datetime.now(timezone.utc).strftime(config.SCENE_ID_TIME_FORMAT)
    return f"{config.SCENE_ID_PREFIX}{stamp}-{secrets.token_hex(config.SCENE_ID_RANDOM_BYTES)}"


def _damaged(path):
    """The error for a scene file that does not have the expected content."""
    logger.debug("scene file has unexpected content: %s", path)
    return BookError(f"A saved file is damaged: {path}.")


def _read_object(path, expected_keys, old_defaults=None):
    """Read a JSON file that must be an object with exactly the expected keys.

    old_defaults maps the fields that an older version of the file did not have to the value they
    are read with. A file that has exactly the keys without those fields is filled in with them.
    """
    data = storage.read_json(path)
    if old_defaults and isinstance(data, dict) and set(data) == set(expected_keys) - set(old_defaults):
        logger.debug("file %s has no %s; read as %s", path, sorted(old_defaults), old_defaults)
        data = {**data, **old_defaults}
    if not isinstance(data, dict) or set(data) != set(expected_keys):
        raise _damaged(path)
    return data


# --- State file of a scene -------------------------------------------------

def create_state(data_dir, slug, scene_id, card_id, setting, difficulty):
    """Write the state file of a new scene, with status "pending", and return the state.

    difficulty is the level the scene is created with (one of DIFFICULTY_LEVELS). A reused scene
    keeps it, because it is read from this file.
    """
    _check_difficulty(difficulty)
    now = storage.utc_now_iso()
    state = {"scene_id": scene_id, "slug": slug, "card_id": card_id, "setting": setting, "difficulty": difficulty,
             "status": config.SCENE_PENDING, "brief_attempts": 0, "created": now, "updated": now}
    storage.write_json_atomic(storage.scene_state_path(data_dir, slug, scene_id), state)
    return state


def _check_difficulty(difficulty):
    """A new scene's difficulty must be one of DIFFICULTY_LEVELS. (null exists only in state files
    written before levels existed; it is never written for a new scene.)"""
    if difficulty not in config.DIFFICULTY_LEVELS:
        raise BookError(f"The difficulty must be one of {', '.join(config.DIFFICULTY_LEVELS)}.")


def load_state(data_dir, slug, scene_id):
    """Read a scene's state file. An unknown status or difficulty or a wrong key is a BookError."""
    path = storage.scene_state_path(data_dir, slug, scene_id)
    state = _read_object(path, config.SCENE_STATE_KEYS, {"difficulty": None})
    if state["difficulty"] is not None and state["difficulty"] not in config.DIFFICULTY_LEVELS:
        logger.debug("scene %s has unknown difficulty %r", scene_id, state["difficulty"])
        raise _damaged(path)
    if state["status"] not in config.SCENE_STATUSES:
        logger.debug("scene %s has unknown status %r", scene_id, state["status"])
        raise BookError(f"The scene {scene_id} has an unknown status: {state['status']!r}.")
    if state["scene_id"] != scene_id or state["slug"] != slug:
        raise _damaged(path)
    return state


def save_state(data_dir, state):
    """Write the state file again with a new "updated" time."""
    state["updated"] = storage.utc_now_iso()
    storage.write_json_atomic(storage.scene_state_path(data_dir, state["slug"], state["scene_id"]), state)


def transition(data_dir, state, new_status):
    """Change the scene's status if the table of allowed changes permits it, and save the state."""
    allowed = TRANSITIONS.get(state["status"])
    if allowed is None or new_status not in allowed:
        logger.debug("scene %s: refused %s -> %s", state["scene_id"], state["status"], new_status)
        raise BookError(f"The scene {state['scene_id']} is {state['status']}; "
                        f"it cannot become {new_status}.")
    logger.debug("scene %s: %s -> %s", state["scene_id"], state["status"], new_status)
    old_status = state["status"]
    state["status"] = new_status
    save_state(data_dir, state)
    checklog.log_check(data_dir, state["slug"], config.CHECK_SCENE_STATUS, scene_id=state["scene_id"],
                       **{"from": old_status, "to": new_status})


def list_states(data_dir, slug):
    """The state of every scene of the book, oldest first."""
    return [load_state(data_dir, slug, path.name[:-len(config.SCENE_STATE_SUFFIX)])
            for path in storage.scene_state_paths(data_dir, slug)]


# --- Answer key of a scene -------------------------------------------------

def write_key(data_dir, slug, scene_id, cards, setting, previous_scenes, focus=None):
    """Write the answer key: the full cards of the scene (the main card first; a pair scene has two),
    the setting, the text of earlier scenes for the main card and the user's focus text (None when the
    scene was not asked for by a focus)."""
    if not 1 <= len(cards) <= config.MAX_SCENE_CARDS:
        raise BookError(f"A scene has from 1 to {config.MAX_SCENE_CARDS} cards.")
    storage.write_json_atomic(storage.scene_key_path(data_dir, slug, scene_id), {
        "schema_version": config.SCHEMA_VERSION, "scene_id": scene_id, "cards": cards,
        "setting": setting, "previous_scenes": previous_scenes, "focus": focus})


def _with_current_key_fields(data, scene_id):
    """An answer key from an older version, with the fields it did not have filled in.

    A key without "focus" is read with focus null. A key with one "card" and no "cards" is read with
    "cards" holding that card. A key of the current shape is returned as it is.
    """
    if not isinstance(data, dict):
        return data
    if "card" in data and "cards" not in data:
        logger.debug("scene key %s has one card; read as a list of one card", scene_id)
        data = {**{field: value for field, value in data.items() if field != "card"}, "cards": [data["card"]]}
    if set(data) == set(config.SCENE_KEY_KEYS_WITHOUT_FOCUS):
        logger.debug("scene key %s has no focus field; read as null", scene_id)
        data = {**data, "focus": None}
    return data


def _key_fields_problem(data):
    """Why the key's "focus" or "cards" value is not usable, or None when both are."""
    if data["focus"] is not None and not (isinstance(data["focus"], str) and data["focus"].strip()):
        return "the focus is not text"
    cards = data["cards"]
    if not isinstance(cards, list) or not 1 <= len(cards) <= config.MAX_SCENE_CARDS \
            or not all(isinstance(card, dict) for card in cards):
        return "the cards are not a list of one or two cards"
    return None


def load_key(data_dir, slug, scene_id):
    """Read a scene's answer key; its "cards" is a list of one or two cards. A wrong set of keys is a BookError.

    A key written by an older version is read as described in _with_current_key_fields.
    """
    path = storage.scene_key_path(data_dir, slug, scene_id)
    data = _with_current_key_fields(storage.read_json(path), scene_id)
    if not isinstance(data, dict) or set(data) != set(config.SCENE_KEY_KEYS):
        raise _damaged(path)
    problem = _key_fields_problem(data)
    if problem:
        logger.debug("scene key %s: %s", scene_id, problem)
        raise _damaged(path)
    return data


# --- Pending brief: the one file the scenario writer may write --------------

def _check_brief_path(data_dir, pending):
    """The brief path must be <data folder>/books/<slug>/scenes/<scene id>.brief.json for the scene it names.

    The data folder is compared by its real path, because prepare writes real
    paths. Any other shape (another folder, a ".." part, another scene's file
    name) is a BookError, so a damaged or planted pending_brief.json cannot
    point the scenario writer at another file.
    """
    brief_path = Path(pending["brief_path"])
    scenes_folder = brief_path.parent
    book_folder = scenes_folder.parent
    storage.validate_scene_id(pending["scene_id"])
    storage.validate_slug(book_folder.name)
    expected = (Path(os.path.realpath(data_dir)) / config.BOOKS_DIR_NAME / book_folder.name
                / config.SCENES_DIR_NAME / (pending["scene_id"] + config.SCENE_BRIEF_SUFFIX))
    if not brief_path.is_absolute() or brief_path != expected:
        logger.debug("pending brief path %s is not %s", brief_path, expected)
        raise _damaged(storage.pending_brief_path(data_dir))


def read_pending_brief(data_dir):
    """The pending brief file as {"scene_id","brief_path"}, or None when the file does not exist.

    The file must have exactly those two keys, both text, and the path must
    be the brief file of that scene. Anything else is a BookError.
    """
    path = storage.pending_brief_path(data_dir)
    if not path.is_file():
        return None
    pending = _read_object(path, config.PENDING_BRIEF_KEYS)
    if not all(isinstance(value, str) for value in pending.values()):
        raise _damaged(path)
    _check_brief_path(data_dir, pending)
    return pending


def write_pending_brief(data_dir, scene_id, brief_path):
    """Name the brief file that the scenario writer may write (by absolute path)."""
    storage.write_json_atomic(storage.pending_brief_path(data_dir),
                              {"scene_id": scene_id, "brief_path": str(brief_path)})


def _supersede_damaged_pending_brief(data_dir, slug, scene_id):
    """Move a pending_brief.json that cannot be read to <data folder>/superseded/ and log it in the book's checks.

    A file that cannot be read cannot be trusted to name this scene, and it
    must not stop the scene from being given up or accepted. It is moved,
    not deleted, so it can still be looked at.
    """
    path = storage.pending_brief_path(data_dir)
    target = storage.supersede(path, data_dir)
    logger.debug("pending brief file was damaged; moved to %s", target)
    checklog.log_check(data_dir, slug, config.CHECK_FILE_SUPERSEDED, scene_id=scene_id,
                       old_path=str(path), new_path=str(target), reason="pending_brief.json was damaged")


def clear_pending_brief(data_dir, slug, scene_id):
    """Delete pending_brief.json if it names this scene. A file that names another scene stays.

    A file that is damaged (wrong keys, not text, a path that is not a brief
    file) is superseded instead of read.
    """
    try:
        pending = read_pending_brief(data_dir)
    except BookError:
        _supersede_damaged_pending_brief(data_dir, slug, scene_id)
        return
    if pending is not None and pending["scene_id"] == scene_id:
        storage.pending_brief_path(data_dir).unlink()
        logger.debug("removed pending brief of scene %s", scene_id)


def scene_in_play(data_dir):
    """True while a scene is being prepared or played: an active scene file or a pending brief file exists."""
    return storage.active_scene_path(data_dir).exists() or storage.pending_brief_path(data_dir).exists()


# --- Active scene: the one scene being played ------------------------------

def current_session_id():
    """The id of the Claude Code session this process runs in, or None when it cannot be read.

    Commands run by Claude Code's Bash tool have it in an environment variable. A missing or
    empty variable (an older Claude Code, a test) gives None, and a scene started with None
    applies to every session.
    """
    value = os.environ.get(config.SESSION_ID_ENV_VAR)
    return value if value else None


def _valid_session_id(value):
    """The owner field is null or a non-empty text."""
    return value is None or (isinstance(value, str) and value != "")


def read_active(data_dir):
    """The active scene file as a dict, or None when no scene is active.

    The file must have exactly ACTIVE_SCENE_KEYS. A file written before the session_id field
    existed is read with session_id None. Any other shape is a BookError.
    """
    path = storage.active_scene_path(data_dir)
    if not path.is_file():
        return None
    data = storage.read_json(path)
    if isinstance(data, dict) and set(data) == set(config.ACTIVE_SCENE_KEYS_WITHOUT_SESSION):
        logger.debug("active scene file has no session_id; read as null")
        data = {**data, "session_id": None}
    if not isinstance(data, dict) or set(data) != set(config.ACTIVE_SCENE_KEYS) or not _valid_session_id(data["session_id"]):
        raise _damaged(path)
    return data


def belongs_to_session(active, hook_input):
    """True if the hook input comes from the session that owns the active scene.

    A scene with no owner (session_id None) applies to every session. A hook input with no session
    id, while the scene has an owner, counts as another session. Subagents send their parent's
    session id, so a subagent of the owning session counts as the owning session.
    """
    owner = active["session_id"]
    if owner is None:
        return True
    caller = hook_input.get("session_id")
    if not isinstance(caller, str):
        logger.debug("scene %s: the hook input has no session id, so it is another session", active["scene_id"])
        return False
    belongs = caller == owner
    if not belongs:
        logger.debug("scene %s belongs to session %s; this is session %s", active["scene_id"], owner, caller)
    return belongs


def read_active_for(data_dir, hook_input):
    """The active scene if the hook input comes from the session that owns it, else None.

    The recording and the voice use this: a session that does not own the scene is treated as if no
    scene were active. The guards do not use it. They apply to every session while a scene is in play
    (scene_in_play), so that owning the scene never decides what a session may read.
    """
    active = read_active(data_dir)
    if active is None or not belongs_to_session(active, hook_input):
        return None
    return active


def write_active(data_dir, scene_id, slug, session_id=None):
    """Write the active scene file for a scene that starts now, at turn 0, owned by the given session."""
    storage.write_json_atomic(storage.active_scene_path(data_dir), {
        "scene_id": scene_id, "slug": slug, "turn": 0,
        "status": config.SCENE_PLAYING, "end_reason": None, "session_id": session_id})
    logger.debug("active scene %s written for session %s", scene_id, session_id)


def save_active(data_dir, active):
    """Write the active scene file again (a new turn number, or the end of the scene).

    The dict must have exactly ACTIVE_SCENE_KEYS, so a typo in a field name
    is a BookError and never reaches the file.
    """
    if set(active) != set(config.ACTIVE_SCENE_KEYS) or not _valid_session_id(active["session_id"]):
        raise BookError("The active scene has the wrong fields, so it was not saved.")
    storage.write_json_atomic(storage.active_scene_path(data_dir), active)


def claim_active(data_dir, session_id):
    """Make the given session the owner of the active scene, and return the scene (None when there is none).

    Used when /practice is started again, for example in a new session after Claude Code was closed
    in the middle of a scene: the new session takes the scene over. A session id of None changes nothing.
    """
    active = read_active(data_dir)
    if active is None or session_id is None or active["session_id"] == session_id:
        return active
    logger.debug("scene %s: owner changes from %s to %s", active["scene_id"], active["session_id"], session_id)
    active = {**active, "session_id": session_id}
    save_active(data_dir, active)
    return active


def clear_active(data_dir, scene_id):
    """Delete active_scene.json if it names this scene. A file that names another scene stays."""
    active = read_active(data_dir)
    if active is not None and active["scene_id"] == scene_id:
        storage.active_scene_path(data_dir).unlink()
        logger.debug("removed active scene file of scene %s", scene_id)
