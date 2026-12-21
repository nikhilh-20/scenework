"""The hooks start and stop the partner's voice. No sound is played and no process is started."""
import subprocess
import sys

import pytest

from scenework import config, debuglog, scene_state, speaker, storage, voice_settings
from scenework.hooks import handlers
from tests.book_factory import good_brief, make_ranked_book
from tests.scene_factory import start_playing_scene

SLUG = "demo"


@pytest.fixture
def scene(data_dir):
    make_ranked_book(data_dir, SLUG)
    debuglog.setup(data_dir)
    return start_playing_scene(data_dir, SLUG)


@pytest.fixture
def spoken(monkeypatch):
    """The texts the hook asked the speaker to say, and the number of times speech was stopped."""
    record = {"texts": [], "stops": 0}
    monkeypatch.setattr(speaker, "start_speaking", lambda data_dir, text: record["texts"].append(text))
    monkeypatch.setattr(speaker, "stop_speaking", lambda data_dir: record.__setitem__("stops", record["stops"] + 1))
    return record


def voice(data_dir, enabled=True):
    voice_settings._write_enabled(data_dir, enabled)


def reply(data_dir, text, **extra):
    """The user says a line, and the model answers with text; returns the Stop hook's answer."""
    handlers.on_prompt_submit({"prompt": "my line"}, data_dir)
    return handlers.on_stop({"last_assistant_message": text, **extra}, data_dir)


def log(data_dir):
    return storage.log_path(data_dir).read_text()


# --- when the voice is off ---------------------------------------------------------------------------------

def test_with_the_voice_off_nothing_is_spoken(data_dir, scene, spoken):
    assert handlers.on_stop({"last_assistant_message": "hello"}, data_dir) is None
    reply(data_dir, "Fine.")
    assert spoken["texts"] == []


def test_with_the_voice_off_no_process_is_started(data_dir, scene, monkeypatch):
    started = []
    monkeypatch.setattr(speaker.subprocess, "Popen", lambda *a, **k: started.append(a))
    reply(data_dir, "Fine.")
    assert started == []


# --- which lines are spoken ----------------------------------------------------------------------------------

def test_the_opening_line_is_spoken_at_the_first_stop_and_only_once(data_dir, scene, spoken):
    voice(data_dir)
    handlers.on_stop({"last_assistant_message": "Here is the scene. Say your first line."}, data_dir)
    handlers.on_stop({"last_assistant_message": "Anything else?"}, data_dir)
    assert spoken["texts"] == [good_brief(scene)["opening_line"]]


def test_a_recorded_reply_is_spoken(data_dir, scene, spoken):
    voice(data_dir)
    handlers.on_stop({"last_assistant_message": "intro"}, data_dir)
    reply(data_dir, "Friday is the deadline.")
    assert spoken["texts"][-1] == "Friday is the deadline." and len(spoken["texts"]) == 2


def test_a_reply_to_a_slash_message_is_not_spoken_again(data_dir, scene, spoken):
    voice(data_dir)
    handlers.on_stop({"last_assistant_message": "intro"}, data_dir)
    reply(data_dir, "Friday is the deadline.")
    handlers.on_prompt_submit({"prompt": "/help"}, data_dir)         # nothing is recorded for a slash message
    handlers.on_stop({"last_assistant_message": "This is the help text."}, data_dir)
    assert len(spoken["texts"]) == 2 and "help text" not in " ".join(spoken["texts"])


def test_the_marker_line_is_not_spoken_but_the_last_words_are(data_dir, scene, spoken):
    voice(data_dir)
    handlers.on_stop({"last_assistant_message": "intro"}, data_dir)
    answer = reply(data_dir, "Deal, send it over.\n[SCENE OVER: deal]")
    assert spoken["texts"][-1] == "Deal, send it over."
    assert answer["decision"] == "block"
    assert scene_state.read_active(data_dir)["status"] == config.SCENE_ENDED


def test_the_hook_answer_is_the_same_with_the_voice_on_or_off(data_dir, scene, spoken):
    voice(data_dir, False)
    handlers.on_stop({"last_assistant_message": "intro"}, data_dir)
    off_answer = reply(data_dir, "Deal.\n[SCENE OVER: walk-away]")
    # The same scene again with the voice on.
    other = data_dir.parent / "data2"
    make_ranked_book(other, SLUG)
    other_scene = start_playing_scene(other, SLUG)
    voice(other)
    handlers.on_stop({"last_assistant_message": "intro"}, other)
    on_answer = reply(other, "Deal.\n[SCENE OVER: walk-away]")
    assert off_answer["decision"] == on_answer["decision"] == "block"
    assert off_answer["reason"].replace(scene, "ID") == on_answer["reason"].replace(other_scene, "ID")
    assert spoken["texts"][-1] == "Deal."


# --- a failing voice never changes the answer ----------------------------------------------------------------

def test_a_speak_failure_does_not_change_the_answer_and_is_logged(data_dir, scene, monkeypatch):
    voice(data_dir)

    def broken(data_dir, text):
        raise OSError("secret audio detail")

    monkeypatch.setattr(speaker, "start_speaking", broken)
    handlers.on_stop({"last_assistant_message": "intro"}, data_dir)
    answer = reply(data_dir, "Bye.\n[SCENE OVER: deal]")
    assert answer["decision"] == "block" and scene_state.read_active(data_dir)["status"] == config.SCENE_ENDED
    assert "could not speak the partner's line" in log(data_dir) and "secret audio detail" in log(data_dir)


def test_a_damaged_voice_setting_does_not_change_the_answer(data_dir, scene, spoken):
    storage.voice_settings_path(data_dir).write_text("oops")
    assert handlers.on_stop({"last_assistant_message": "hello"}, data_dir) is None
    assert spoken["texts"] == [] and "could not speak" in log(data_dir)


def test_a_line_whose_speech_failed_to_start_is_not_tried_again(data_dir, scene, monkeypatch):
    voice(data_dir)
    attempts = []

    def broken(data_dir, text):
        attempts.append(text)
        raise OSError("no")

    monkeypatch.setattr(speaker, "start_speaking", broken)
    handlers.on_stop({"last_assistant_message": "a"}, data_dir)
    handlers.on_stop({"last_assistant_message": "b"}, data_dir)
    assert len(attempts) == 1


# --- the speaker process is started safely from the hook -----------------------------------------------------

def test_the_hook_starts_the_speaker_with_the_line_on_stdin_only(data_dir, scene, monkeypatch):
    voice(data_dir)
    starts = []

    class Process:
        pid = 1

        class stdin:
            data = b""
            write = classmethod(lambda cls, data: setattr(cls, "data", data))
            close = classmethod(lambda cls: None)

    monkeypatch.setattr(speaker, "stop_speaking", lambda d: None)
    monkeypatch.setattr(speaker.subprocess, "Popen", lambda command, **kw: starts.append((command, kw)) or Process)
    handlers.on_stop({"last_assistant_message": "intro"}, data_dir)
    [(command, kwargs)] = starts
    assert command == [sys.executable, "-m", "scenework.speaker", str(data_dir)] and kwargs["shell"] is False
    assert Process.stdin.data.decode() == good_brief(scene)["opening_line"]
    assert good_brief(scene)["opening_line"] not in " ".join(command)


# --- the prompt hook cuts the voice off ----------------------------------------------------------------------

def test_a_user_message_stops_the_speech_before_the_prompt_work(data_dir, scene, monkeypatch):
    order = []
    monkeypatch.setattr(speaker, "stop_speaking", lambda d: order.append("stop"))
    from scenework import roleplay
    real = roleplay.on_prompt
    monkeypatch.setattr(roleplay, "on_prompt", lambda *a, **k: order.append("prompt") or real(*a, **k))
    answer = handlers.on_prompt_submit({"prompt": "hello"}, data_dir)
    assert order == ["stop", "prompt"] and answer is not None


def test_the_speech_is_stopped_for_every_message_even_with_the_voice_off(data_dir, scene, spoken):
    handlers.on_prompt_submit({"prompt": "hello"}, data_dir)
    handlers.on_prompt_submit({"prompt": "/help"}, data_dir)
    handlers.on_prompt_submit({"prompt": "stop"}, data_dir)
    assert spoken["stops"] == 3


def test_a_failed_stop_is_logged_and_the_prompt_still_works(data_dir, scene, monkeypatch):
    def broken(data_dir):
        raise PermissionError("secret kill detail")

    monkeypatch.setattr(speaker, "stop_speaking", broken)
    answer = handlers.on_prompt_submit({"prompt": "hello"}, data_dir)
    assert answer["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    assert scene_state.read_active(data_dir)["turn"] == 1
    assert "could not stop the speech" in log(data_dir) and "secret kill detail" in log(data_dir)


def test_the_stop_word_still_ends_the_scene_after_stopping_the_speech(data_dir, scene, spoken):
    handlers.on_prompt_submit({"prompt": "stop"}, data_dir)
    assert scene_state.read_active(data_dir)["status"] == config.SCENE_ENDED and spoken["stops"] == 1


def test_a_real_stop_with_no_speaker_running_is_harmless(data_dir, scene):
    assert handlers.on_prompt_submit({"prompt": "hello"}, data_dir) is not None
