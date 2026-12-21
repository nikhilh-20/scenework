"""The recording and the voice of a scene belong to the Claude Code session that started it (or last resumed it).

The scene's guards apply to every session in the folder and do not depend on the owner."""
import json

import pytest

from scenework import config, roleplay, scene_state, scenes, speaker, storage, voice_settings
from scenework.errors import BookError
from scenework.hooks import answer_key_guard, bash_guard, handlers, scene_write_guard
from tests.book_factory import make_ranked_book
from tests.scene_factory import read_transcript, start_playing_scene

SLUG = "demo"
OWNER = "session-owner"
OTHER = "session-other"
SCENE = "s20260101-000001-aaaa"
BOOK_TOOL = ".venv/bin/python -m scenework scene status"
SHELL_COMMAND = "cat data/profile.json"


@pytest.fixture
def owned(data_dir, monkeypatch):
    """A scene being played that the session OWNER started."""
    make_ranked_book(data_dir, SLUG)
    monkeypatch.setenv(config.SESSION_ID_ENV_VAR, OWNER)
    return start_playing_scene(data_dir, SLUG)


@pytest.fixture
def unowned(data_dir):
    """A scene being played that was started with no session id (the variable was not set)."""
    make_ranked_book(data_dir, SLUG)
    return start_playing_scene(data_dir, SLUG)


def active(data_dir):
    return scene_state.read_active(data_dir)


# --- the session id at scene start ---------------------------------------------------------------------------

def test_the_session_id_is_read_from_the_environment(monkeypatch):
    monkeypatch.setenv(config.SESSION_ID_ENV_VAR, "abc-123")
    assert scene_state.current_session_id() == "abc-123"


@pytest.mark.parametrize("value", [None, ""])
def test_a_missing_or_empty_variable_gives_none(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(config.SESSION_ID_ENV_VAR, raising=False)
    else:
        monkeypatch.setenv(config.SESSION_ID_ENV_VAR, value)
    assert scene_state.current_session_id() is None


def test_scene_start_stores_the_session_id(data_dir, owned):
    assert active(data_dir)["session_id"] == OWNER
    assert json.loads(storage.active_scene_path(data_dir).read_text())["session_id"] == OWNER


@pytest.mark.parametrize("value", [None, ""])
def test_scene_start_without_the_variable_stores_null(data_dir, monkeypatch, value):
    make_ranked_book(data_dir, SLUG)
    if value is not None:
        monkeypatch.setenv(config.SESSION_ID_ENV_VAR, value)
    start_playing_scene(data_dir, SLUG)
    assert json.loads(storage.active_scene_path(data_dir).read_text())["session_id"] is None


# --- the active scene file -----------------------------------------------------------------------------------

def test_an_old_file_without_the_key_is_read_as_null(data_dir):
    storage.write_json_atomic(storage.active_scene_path(data_dir), {
        "scene_id": SCENE, "slug": SLUG, "turn": 3, "status": "playing", "end_reason": None})
    assert scene_state.read_active(data_dir)["session_id"] is None


@pytest.mark.parametrize("extra", [{"session_id": 5}, {"session_id": ""}, {"session_id": ["a"]}, {"other": 1}])
def test_a_bad_owner_or_an_unknown_key_is_rejected(data_dir, extra):
    base = {"scene_id": SCENE, "slug": SLUG, "turn": 0, "status": "playing", "end_reason": None}
    storage.write_json_atomic(storage.active_scene_path(data_dir), {**base, **extra})
    with pytest.raises(BookError, match="damaged"):
        scene_state.read_active(data_dir)


def test_an_unknown_key_next_to_the_owner_is_rejected(data_dir):
    scene_state.write_active(data_dir, SCENE, SLUG, OWNER)
    saved = json.loads(storage.active_scene_path(data_dir).read_text())
    storage.write_json_atomic(storage.active_scene_path(data_dir), {**saved, "extra": 1})
    with pytest.raises(BookError, match="damaged"):
        scene_state.read_active(data_dir)


@pytest.mark.parametrize("value", [5, "", ["x"]])
def test_save_active_rejects_a_bad_owner(data_dir, value):
    scene_state.write_active(data_dir, SCENE, SLUG, OWNER)
    with pytest.raises(BookError):
        scene_state.save_active(data_dir, {**scene_state.read_active(data_dir), "session_id": value})


def test_turns_and_the_end_keep_the_owner(data_dir, owned):
    roleplay.on_prompt({"prompt": "hello", "session_id": OWNER}, data_dir)
    scenes.end_scene(data_dir, active(data_dir), config.END_REASON_DEAL)
    assert active(data_dir)["session_id"] == OWNER and active(data_dir)["turn"] == 1


# --- who owns the scene --------------------------------------------------------------------------------------

def test_the_owner_session_belongs(data_dir, owned):
    assert scene_state.read_active_for(data_dir, {"session_id": OWNER}) == active(data_dir)


def test_another_session_does_not_belong(data_dir, owned):
    assert scene_state.read_active_for(data_dir, {"session_id": OTHER}) is None


def test_a_scene_with_no_owner_belongs_to_every_session(data_dir, unowned):
    for hook_input in ({"session_id": OTHER}, {}, {"session_id": None}):
        assert scene_state.read_active_for(data_dir, hook_input) == active(data_dir)


@pytest.mark.parametrize("hook_input", [{}, {"session_id": None}, {"session_id": 7}])
def test_a_hook_input_without_a_session_id_is_another_session(data_dir, owned, hook_input):
    assert scene_state.read_active_for(data_dir, hook_input) is None


def test_no_scene_is_none_for_every_session(data_dir):
    assert scene_state.read_active_for(data_dir, {"session_id": OWNER}) is None


def test_a_session_that_does_not_belong_is_logged(data_dir, owned):
    from scenework import debuglog
    debuglog.setup(data_dir)
    scene_state.read_active_for(data_dir, {"session_id": OTHER})
    assert f"belongs to session {OWNER}" in storage.log_path(data_dir).read_text()


# --- taking a scene over -------------------------------------------------------------------------------------

def test_claim_changes_the_owner(data_dir, owned):
    assert scene_state.claim_active(data_dir, OTHER)["session_id"] == OTHER
    assert active(data_dir)["session_id"] == OTHER


def test_claim_by_the_owner_changes_nothing(data_dir, owned):
    before = storage.active_scene_path(data_dir).read_text()
    scene_state.claim_active(data_dir, OWNER)
    assert storage.active_scene_path(data_dir).read_text() == before


def test_claim_without_a_session_id_changes_nothing(data_dir, owned):
    assert scene_state.claim_active(data_dir, None)["session_id"] == OWNER


def test_claim_without_a_scene_is_none(data_dir):
    assert scene_state.claim_active(data_dir, OWNER) is None


def test_scene_status_gives_the_scene_to_the_session_that_asks(data_dir, owned, monkeypatch):
    monkeypatch.setenv(config.SESSION_ID_ENV_VAR, OTHER)
    assert scenes.scene_status(data_dir)["session_id"] == OTHER
    assert roleplay.on_prompt({"prompt": "hi", "session_id": OTHER}, data_dir) is not None
    assert roleplay.on_prompt({"prompt": "hi", "session_id": OWNER}, data_dir) is None


def test_scene_status_without_the_variable_keeps_the_owner(data_dir, owned, monkeypatch):
    monkeypatch.delenv(config.SESSION_ID_ENV_VAR)
    assert scenes.scene_status(data_dir)["session_id"] == OWNER


def test_scene_status_without_a_scene(data_dir, monkeypatch):
    monkeypatch.setenv(config.SESSION_ID_ENV_VAR, OWNER)
    assert scenes.scene_status(data_dir) == {"active": None}


# --- the roleplay hooks --------------------------------------------------------------------------------------

def test_the_owner_message_is_recorded_and_gets_the_brief(data_dir, owned):
    answer = roleplay.on_prompt({"prompt": "my line", "session_id": OWNER}, data_dir)
    assert "additionalContext" in answer["hookSpecificOutput"]
    assert [l["text"] for l in read_transcript(data_dir, owned) if l["speaker"] == "user"] == ["my line"]


def test_another_session_message_is_not_recorded_and_gets_nothing(data_dir, owned):
    assert roleplay.on_prompt({"prompt": "my line", "session_id": OTHER}, data_dir) is None
    assert [l for l in read_transcript(data_dir, owned) if l["speaker"] == "user"] == []
    assert active(data_dir)["turn"] == 0


def test_another_session_cannot_end_the_scene_with_the_stop_word(data_dir, owned):
    assert roleplay.on_prompt({"prompt": "stop", "session_id": OTHER}, data_dir) is None
    assert active(data_dir)["status"] == config.SCENE_PLAYING


def test_a_message_with_no_session_id_is_another_session(data_dir, owned):
    assert roleplay.on_prompt({"prompt": "my line"}, data_dir) is None


def test_with_no_owner_the_old_behaviour_holds_for_every_session(data_dir, unowned):
    assert roleplay.on_prompt({"prompt": "my line", "session_id": OTHER}, data_dir) is not None
    assert roleplay.on_prompt({"prompt": "again"}, data_dir) is not None


def test_the_owner_reply_is_recorded_and_can_end_the_scene(data_dir, owned):
    roleplay.on_prompt({"prompt": "my line", "session_id": OWNER}, data_dir)
    answer = roleplay.on_stop({"last_assistant_message": "Fine.\n[SCENE OVER: deal]", "session_id": OWNER}, data_dir)
    assert answer["decision"] == "block" and active(data_dir)["status"] == config.SCENE_ENDED
    assert read_transcript(data_dir, owned)[-1]["text"] == "Fine."


def test_another_session_reply_is_not_recorded_and_cannot_end_the_scene(data_dir, owned):
    roleplay.on_prompt({"prompt": "my line", "session_id": OWNER}, data_dir)
    lines_before = read_transcript(data_dir, owned)
    answer = roleplay.on_stop({"last_assistant_message": "Hello.\n[SCENE OVER: deal]", "session_id": OTHER}, data_dir)
    assert answer is None and read_transcript(data_dir, owned) == lines_before
    assert active(data_dir)["status"] == config.SCENE_PLAYING


# --- the handlers: usage log and voice -----------------------------------------------------------------------

@pytest.fixture
def spoken(monkeypatch):
    record = {"texts": [], "stops": 0}
    monkeypatch.setattr(speaker, "start_speaking", lambda data_dir, text: record["texts"].append(text))
    monkeypatch.setattr(speaker, "stop_speaking", lambda data_dir: record.__setitem__("stops", record["stops"] + 1))
    return record


def test_another_session_stop_is_not_spoken_but_the_owner_stop_is(data_dir, owned, spoken):
    voice_settings._write_enabled(data_dir, True)
    handlers.on_stop({"last_assistant_message": "hello", "session_id": OTHER}, data_dir)
    assert spoken["texts"] == []
    handlers.on_stop({"last_assistant_message": "hello", "session_id": OWNER}, data_dir)
    assert len(spoken["texts"]) == 1


def test_a_stop_without_a_session_id_is_not_spoken(data_dir, owned, spoken):
    voice_settings._write_enabled(data_dir, True)
    handlers.on_stop({"last_assistant_message": "hello"}, data_dir)
    assert spoken["texts"] == []


def test_a_message_in_another_session_does_not_cut_the_voice_off(data_dir, owned, spoken):
    handlers.on_prompt_submit({"prompt": "hello", "session_id": OTHER}, data_dir)
    assert spoken["stops"] == 0
    handlers.on_prompt_submit({"prompt": "hello", "session_id": OWNER}, data_dir)
    assert spoken["stops"] == 1


def test_the_voice_is_cut_off_when_there_is_no_scene_or_no_owner(data_dir, spoken):
    handlers.on_prompt_submit({"prompt": "hello", "session_id": OTHER}, data_dir)
    assert spoken["stops"] == 1


def test_the_voice_is_cut_off_by_any_session_when_the_scene_has_no_owner(data_dir, unowned, spoken):
    handlers.on_prompt_submit({"prompt": "hello", "session_id": OTHER}, data_dir)
    assert spoken["stops"] == 1


def test_the_stop_word_in_another_session_logs_no_usage_and_does_not_end_the_scene(data_dir, owned, spoken):
    handlers.on_prompt_submit({"prompt": "stop", "session_id": OTHER}, data_dir)
    assert active(data_dir)["status"] == config.SCENE_PLAYING
    assert not storage.usage_log_path(data_dir).exists()


# --- the guards do not depend on the session ----------------------------------------------------------------

SESSIONS = [OWNER, OTHER, None]          # the owner, another session, and a hook input with no session id


def bash(command, session_id=OWNER, agent=None):
    hook_input = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(config.PROJECT_ROOT)}
    if session_id is not None:
        hook_input["session_id"] = session_id
    if agent is not None:
        hook_input["agent_type"] = agent
    return hook_input


def read_call(path, session_id=OWNER, agent=None, tool="Read", **tool_input):
    hook_input = {"tool_name": tool, "tool_input": {"file_path": str(path), **tool_input},
                  "cwd": str(config.PROJECT_ROOT)}
    if session_id is not None:
        hook_input["session_id"] = session_id
    if agent is not None:
        hook_input["agent_type"] = agent
    return hook_input


@pytest.mark.parametrize("session_id", SESSIONS)
def test_the_bash_guard_restricts_every_session_during_a_scene(data_dir, owned, session_id):
    assert bash_guard.decide(bash(SHELL_COMMAND, session_id), data_dir) == bash_guard.DENY_REASON
    assert bash_guard.decide(bash(BOOK_TOOL, session_id), data_dir) is None


@pytest.mark.parametrize("session_id", SESSIONS)
def test_the_bash_guard_restricts_every_session_when_the_scene_has_no_owner(data_dir, unowned, session_id):
    assert bash_guard.decide(bash(SHELL_COMMAND, session_id), data_dir) == bash_guard.DENY_REASON


@pytest.mark.parametrize("session_id", SESSIONS)
def test_the_bash_guard_restricts_every_session_while_a_brief_is_pending(data_dir, session_id):
    scene_state.write_pending_brief(data_dir, SCENE, storage.scene_brief_path(data_dir, SLUG, SCENE).resolve())
    assert bash_guard.decide(bash(SHELL_COMMAND, session_id), data_dir) == bash_guard.DENY_REASON


@pytest.mark.parametrize("session_id", SESSIONS)
def test_a_damaged_active_file_restricts_every_session(data_dir, session_id):
    data_dir.mkdir(parents=True)
    storage.active_scene_path(data_dir).write_text("{}")
    assert bash_guard.decide(bash(SHELL_COMMAND, session_id), data_dir) == bash_guard.DENY_REASON


def test_the_bash_guard_still_restricts_the_old_owner_after_another_window_takes_the_scene_over(
        data_dir, owned, monkeypatch):
    monkeypatch.setenv(config.SESSION_ID_ENV_VAR, OTHER)
    scenes.scene_status(data_dir)                       # another window runs /practice and claims the scene
    for session_id in SESSIONS:
        assert bash_guard.decide(bash(SHELL_COMMAND, session_id), data_dir) == bash_guard.DENY_REASON


@pytest.mark.parametrize("session_id", SESSIONS)
def test_a_subagent_is_still_not_judged_by_the_bash_guard(data_dir, owned, session_id):
    assert bash_guard.decide(bash(SHELL_COMMAND, session_id, agent="judge"), data_dir) is None


@pytest.mark.parametrize("session_id", SESSIONS)
def test_the_read_guard_blocks_the_data_folder_for_every_session_during_a_scene(data_dir, owned, session_id):
    assert answer_key_guard.decide(read_call(data_dir / "profile.json", session_id), data_dir) is not None
    assert answer_key_guard.decide(read_call(data_dir / "books/demo/cards/01.json", session_id), data_dir) is not None
    assert answer_key_guard.decide(read_call(data_dir / f"books/demo/scenes/{owned}.key.json", session_id),
                                   data_dir) is not None


@pytest.mark.parametrize("session_id", SESSIONS)
def test_a_search_above_the_data_folder_is_blocked_for_every_session_during_a_scene(data_dir, owned, session_id):
    search = {"tool_name": "Grep", "tool_input": {"pattern": "x", "path": str(data_dir.parent)},
              "cwd": str(data_dir.parent)}
    if session_id is not None:
        search["session_id"] = session_id
    assert answer_key_guard.decide(search, data_dir) is not None


@pytest.mark.parametrize("session_id", SESSIONS)
def test_the_listed_agents_may_still_read_during_a_scene(data_dir, owned, session_id):
    assert answer_key_guard.decide(read_call(data_dir / "books/demo/cards/01.json", session_id, agent="judge"),
                                   data_dir) is None


@pytest.mark.parametrize("session_id", SESSIONS)
def test_the_read_guard_blocks_every_session_when_the_scene_has_no_owner_or_a_brief_is_pending(
        data_dir, unowned, session_id):
    assert answer_key_guard.decide(read_call(data_dir / "profile.json", session_id), data_dir) is not None
    storage.active_scene_path(data_dir).unlink()
    scene_state.write_pending_brief(data_dir, SCENE, storage.scene_brief_path(data_dir, SLUG, SCENE).resolve())
    assert answer_key_guard.decide(read_call(data_dir / "profile.json", session_id), data_dir) is not None


def test_the_read_guard_still_blocks_every_session_after_another_window_takes_the_scene_over(
        data_dir, owned, monkeypatch):
    monkeypatch.setenv(config.SESSION_ID_ENV_VAR, OTHER)
    scenes.scene_status(data_dir)
    for session_id in SESSIONS:
        assert answer_key_guard.decide(read_call(data_dir / "profile.json", session_id), data_dir) is not None


def test_the_guards_do_not_use_the_owner_of_the_scene():
    """The owner check is only for recording and the voice: the guard modules never call it."""
    import inspect
    for module in (bash_guard, answer_key_guard):
        source = inspect.getsource(module)
        assert "read_active" not in source and "belongs_to_session" not in source and "_for(" not in source


def test_the_write_guard_does_not_depend_on_the_session(data_dir, owned):
    """It judges only the scenario writer and the pending brief file; the owner of the active scene plays no part."""
    brief = storage.scene_brief_path(data_dir, SLUG, SCENE).resolve()
    scene_state.write_pending_brief(data_dir, SCENE, brief)
    for session_id in SESSIONS:
        call = {"tool_name": "Write", "tool_input": {"file_path": str(brief)}, "cwd": "/",
                "agent_type": "scenario-writer", "agent_id": "a1"}
        if session_id:
            call["session_id"] = session_id
        assert scene_write_guard.decide(call, data_dir) is None
        other_file = {**call, "tool_input": {"file_path": str(data_dir / "profile.json")}}
        assert scene_write_guard.decide(other_file, data_dir) is not None
