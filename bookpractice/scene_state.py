"""Files that hold the state of scenes: the scene's state file, its answer key, the active scene
and the pending brief. This module only reads, writes and checks them; the steps live in scenes.py."""
import logging
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path

from bookpractice import checklog, config, storage
from bookpractice.errors import BookError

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


def _read_object(path, expected_keys):
    """Read a JSON file that must be an object with exactly the expected keys."""
    data = storage.read_json(path)
    if not isinstance(data, dict) or set(data) != set(expected_keys):
        raise _damaged(path)
    return data


# --- State file of a scene -------------------------------------------------

def create_state(data_dir, slug, scene_id, card_id, setting):
    """Write the state file of a new scene, with status "pending", and return the state."""
    now = storage.utc_now_iso()
    state = {"scene_id": scene_id, "slug": slug, "card_id": card_id, "setting": setting,
             "status": config.SCENE_PENDING, "brief_attempts": 0, "created": now, "updated": now}
    storage.write_json_atomic(storage.scene_state_path(data_dir, slug, scene_id), state)
    return state


def load_state(data_dir, slug, scene_id):
    """Read a scene's state file. An unknown status or a wrong key is a BookError."""
    path = storage.scene_state_path(data_dir, slug, scene_id)
    state = _read_object(path, config.SCENE_STATE_KEYS)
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

def write_key(data_dir, slug, scene_id, card, setting, previous_scenes):
    """Write the answer key: the full card, the setting and the text of earlier scenes for this card."""
    storage.write_json_atomic(storage.scene_key_path(data_dir, slug, scene_id), {
        "schema_version": config.SCHEMA_VERSION, "scene_id": scene_id, "card": card,
        "setting": setting, "previous_scenes": previous_scenes})


def load_key(data_dir, slug, scene_id):
    """Read a scene's answer key. A wrong set of keys is a BookError."""
    return _read_object(storage.scene_key_path(data_dir, slug, scene_id), config.SCENE_KEY_KEYS)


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

def read_active(data_dir):
    """The active scene file as a dict, or None when no scene is active."""
    path = storage.active_scene_path(data_dir)
    if not path.is_file():
        return None
    return _read_object(path, config.ACTIVE_SCENE_KEYS)


def write_active(data_dir, scene_id, slug):
    """Write the active scene file for a scene that starts now, at turn 0."""
    storage.write_json_atomic(storage.active_scene_path(data_dir), {
        "scene_id": scene_id, "slug": slug, "turn": 0,
        "status": config.SCENE_PLAYING, "end_reason": None})


def save_active(data_dir, active):
    """Write the active scene file again (a new turn number, or the end of the scene).

    The dict must have exactly ACTIVE_SCENE_KEYS, so a typo in a field name
    is a BookError and never reaches the file.
    """
    if set(active) != set(config.ACTIVE_SCENE_KEYS):
        raise BookError("The active scene has the wrong fields, so it was not saved.")
    storage.write_json_atomic(storage.active_scene_path(data_dir), active)


def clear_active(data_dir, scene_id):
    """Delete active_scene.json if it names this scene. A file that names another scene stays."""
    active = read_active(data_dir)
    if active is not None and active["scene_id"] == scene_id:
        storage.active_scene_path(data_dir).unlink()
        logger.debug("removed active scene file of scene %s", scene_id)
