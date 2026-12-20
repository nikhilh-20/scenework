import json

import pytest

from bookpractice import config, roleplay, scene_state, storage
from bookpractice.errors import BookError
from tests.book_factory import good_brief, make_ranked_book
from tests.scene_factory import read_transcript, start_playing_scene, write_templates

SLUG = "demo"


@pytest.fixture
def tpl(tmp_path):
    return write_templates(tmp_path / "templates")


@pytest.fixture
def scene(data_dir):
    make_ranked_book(data_dir, SLUG)
    return start_playing_scene(data_dir, SLUG)


def spoken(data_dir, scene):
    """The transcript lines after the opening line, which "scene start" wrote at turn 0."""
    first, *rest = read_transcript(data_dir, scene)
    assert (first["speaker"], first["turn"], first["text"]) == ("partner", 0, good_brief(scene)["opening_line"])
    return rest


def prompt(data_dir, tpl, text):
    return roleplay.on_prompt({"prompt": text}, data_dir, tpl)


def stop(data_dir, tpl, message, **extra):
    return roleplay.on_stop({"last_assistant_message": message, **extra}, data_dir, tpl)


def context(answer):
    assert answer["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    return answer["hookSpecificOutput"]["additionalContext"]


def active(data_dir):
    return scene_state.read_active(data_dir)


def state(data_dir, scene):
    return scene_state.load_state(data_dir, SLUG, scene)


# --- prompt hook -----------------------------------------------------------------------------------------

def test_no_active_scene_gives_no_answer_and_records_nothing(data_dir, tpl):
    assert prompt(data_dir, tpl, "hello") is None
    assert not data_dir.exists() or not list(data_dir.rglob("*.jsonl"))


def test_a_slash_message_gives_no_answer_and_is_not_recorded(data_dir, tpl, scene):
    assert prompt(data_dir, tpl, "/practice") is None
    assert active(data_dir)["turn"] == 0 and spoken(data_dir, scene) == []


def test_a_normal_turn_counts_records_the_exact_text_and_adds_the_brief(data_dir, tpl, scene):
    text = '  I hear you,  "Dana" — tell me more.  '
    answer = context(prompt(data_dir, tpl, text))
    assert active(data_dir)["turn"] == 1
    [line] = spoken(data_dir, scene)
    assert (line["speaker"], line["turn"], line["text"]) == ("user", 1, text)
    brief = json.loads(answer.split("BRIEF ")[1].split("\n")[0])
    assert brief["opening_line"] == good_brief(scene)["opening_line"] and "profile_basis" not in brief
    assert brief["leaves_if"] == good_brief(scene)["leaves_if"]
    assert brief["how_they_argue"] == good_brief(scene)["how_they_argue"]
    assert answer.startswith("TURN 1\n")


def test_the_turn_number_goes_up_with_every_message(data_dir, tpl, scene):
    for expected in (1, 2, 3):
        assert f"TURN {expected}\n" in context(prompt(data_dir, tpl, f"line {expected}"))
    assert [l["turn"] for l in spoken(data_dir, scene)] == [1, 2, 3]


def test_the_partner_text_has_no_profile_basis_but_has_leaves_if_and_how_they_argue(data_dir, tpl, scene):
    answer = context(prompt(data_dir, tpl, "hello"))
    assert good_brief(scene)["profile_basis"] not in answer and "profile_basis" not in answer
    assert good_brief(scene)["leaves_if"] in answer
    assert good_brief(scene)["how_they_argue"] in answer


def test_an_older_brief_without_how_they_argue_still_plays(data_dir, tpl, scene):
    # Briefs written before the field existed are never checked again, so a scene that uses one
    # must still get the brief and the partner's rules on every turn.
    path = storage.scene_brief_path(data_dir, SLUG, scene)
    brief = json.loads(path.read_text())
    del brief["how_they_argue"]
    path.write_text(json.dumps(brief))
    answer = context(prompt(data_dir, tpl, "hello"))
    assert good_brief(scene)["leaves_if"] in answer and "how_they_argue" not in answer.split("BRIEF ")[1].split("\n")[0]
    assert active(data_dir)["turn"] == 1


def test_a_scene_goes_past_ten_turns_without_ending(data_dir, tpl, scene):
    for n in range(1, 26):
        answer = context(prompt(data_dir, tpl, f"line {n}"))
        assert answer.startswith(f"TURN {n}\n")
        assert stop(data_dir, tpl, f"reply {n}") is None
    assert active(data_dir)["status"] == "playing" and active(data_dir)["turn"] == 25
    assert state(data_dir, scene)["status"] == "playing"
    assert len(spoken(data_dir, scene)) == 50
    assert spoken(data_dir, scene)[-1]["text"] == "reply 25"


@pytest.mark.parametrize("word", ["stop", "STOP", "  Stop \n", "sToP"])
def test_the_stop_word_ends_the_scene_in_any_case_and_is_not_recorded(data_dir, tpl, scene, word):
    assert context(prompt(data_dir, tpl, word)) == "USER STOPPED"
    assert active(data_dir)["status"] == "ended" and active(data_dir)["end_reason"] == "user-stop"
    assert state(data_dir, scene)["status"] == "ended"
    assert spoken(data_dir, scene) == []


@pytest.mark.parametrize("text", ["stop it", "please stop", "stopping", ""])
def test_other_text_with_stop_in_it_is_a_normal_turn(data_dir, tpl, scene, text):
    assert "TURN 1\n" in context(prompt(data_dir, tpl, text))


def test_an_ended_scene_tells_the_model_to_finish(data_dir, tpl, scene):
    prompt(data_dir, tpl, "stop")
    answer = context(prompt(data_dir, tpl, "anything more"))
    assert answer == f"SCENE {scene} OVER BECAUSE user-stop"
    assert spoken(data_dir, scene) == []


def test_a_message_with_no_prompt_text_raises_for_the_hook_to_log(data_dir, tpl, scene):
    with pytest.raises(ValueError, match="no prompt text"):
        roleplay.on_prompt({}, data_dir, tpl)


def test_an_active_scene_with_an_unknown_status_raises(data_dir, tpl, scene):
    storage.write_json_atomic(storage.active_scene_path(data_dir), {**active(data_dir), "status": "finished"})
    with pytest.raises(ValueError, match="status"):
        prompt(data_dir, tpl, "hi")


def test_a_missing_template_raises_and_records_nothing_before_it_is_read(data_dir, tmp_path, scene):
    with pytest.raises(BookError, match="template is missing"):
        prompt(data_dir, tmp_path / "empty", "hi")


def test_a_damaged_active_file_raises(data_dir, tpl, scene):
    storage.active_scene_path(data_dir).write_text("{}")
    with pytest.raises(BookError, match="damaged"):
        prompt(data_dir, tpl, "hi")


# --- split_end_marker ------------------------------------------------------------------------------------

@pytest.mark.parametrize("text,rest,reason", [
    ("Fine, deal.\n[SCENE OVER: deal]", "Fine, deal.", "deal"),
    ("Goodbye.\n  [SCENE OVER: walk-away]  \n", "Goodbye.", "walk-away"),
    ("a\n[SCENE OVER: deal]\nb", "a\nb", "deal"),
    ("[SCENE OVER: deal]", "", "deal"),
    ("First.\n[SCENE OVER: walk-away]\n[SCENE OVER: deal]", "First.", "walk-away"),
    ("No marker here.", "No marker here.", None),
    ("I will say [SCENE OVER: deal] in a sentence.", "I will say [SCENE OVER: deal] in a sentence.", None),
    ("[SCENE OVER: maybe]", "[SCENE OVER: maybe]", None),
    ("[scene over: deal]", "[scene over: deal]", None),
    ("[SCENE OVER: deal] now", "[SCENE OVER: deal] now", None),
])
def test_split_end_marker(text, rest, reason):
    assert roleplay.split_end_marker(text) == (rest, reason)


# --- stop hook -------------------------------------------------------------------------------------------

def test_stop_with_no_scene_does_nothing(data_dir, tpl):
    assert stop(data_dir, tpl, "hello") is None


def test_stop_records_nothing_at_turn_zero_and_does_not_end_the_scene(data_dir, tpl, scene):
    assert stop(data_dir, tpl, "You are talking to Dana.\nI need a straight answer.") is None
    assert stop(data_dir, tpl, "x\n[SCENE OVER: deal]") is None
    assert spoken(data_dir, scene) == [] and active(data_dir)["status"] == "playing"


def test_stop_records_a_normal_reply_at_the_current_turn(data_dir, tpl, scene):
    prompt(data_dir, tpl, "hi")
    assert stop(data_dir, tpl, "  Reply text.  ") is None
    assert [(l["speaker"], l["turn"], l["text"]) for l in spoken(data_dir, scene)] == [
        ("user", 1, "hi"), ("partner", 1, "Reply text.")]
    assert active(data_dir)["status"] == "playing"


@pytest.mark.parametrize("marker", ["deal", "walk-away"])
def test_a_marker_is_removed_ends_the_scene_and_blocks_with_the_finish_text(data_dir, tpl, scene, marker):
    prompt(data_dir, tpl, "hi")
    answer = stop(data_dir, tpl, f"Agreed.\n[SCENE OVER: {marker}]")
    assert answer == {"decision": "block", "reason": f"SCENE {scene} OVER BECAUSE {marker}"}
    assert spoken(data_dir, scene)[-1]["text"] == "Agreed."
    assert active(data_dir)["status"] == "ended" and active(data_dir)["end_reason"] == marker
    assert state(data_dir, scene)["status"] == "ended"


def test_a_marker_inside_a_sentence_is_not_a_marker(data_dir, tpl, scene):
    prompt(data_dir, tpl, "hi")
    text = "Do not write [SCENE OVER: deal] yet."
    assert stop(data_dir, tpl, text) is None
    assert spoken(data_dir, scene)[-1]["text"] == text and active(data_dir)["status"] == "playing"


def test_a_reply_that_is_only_a_marker_records_nothing_but_ends_the_scene(data_dir, tpl, scene):
    prompt(data_dir, tpl, "hi")
    assert stop(data_dir, tpl, "[SCENE OVER: walk-away]")["decision"] == "block"
    assert [l["speaker"] for l in spoken(data_dir, scene)] == ["user"]


@pytest.mark.parametrize("marker", ["deal", "walk-away"])
def test_a_marker_ends_a_long_scene_too(data_dir, tpl, scene, marker):
    for n in range(1, 26):
        prompt(data_dir, tpl, f"line {n}")
        assert stop(data_dir, tpl, f"reply {n}") is None
    prompt(data_dir, tpl, "line 26")
    answer = stop(data_dir, tpl, f"ok\n[SCENE OVER: {marker}]")
    assert answer["reason"].endswith(f"BECAUSE {marker}")
    assert active(data_dir)["end_reason"] == marker and active(data_dir)["turn"] == 26


def test_the_stop_word_ends_a_long_scene_too(data_dir, tpl, scene):
    for n in range(1, 26):
        prompt(data_dir, tpl, f"line {n}")
        stop(data_dir, tpl, f"reply {n}")
    assert context(prompt(data_dir, tpl, "stop")) == "USER STOPPED"
    assert active(data_dir)["end_reason"] == "user-stop" and len(spoken(data_dir, scene)) == 50


def test_stop_does_nothing_when_the_scene_is_not_playing(data_dir, tpl, scene):
    prompt(data_dir, tpl, "stop")
    assert stop(data_dir, tpl, "late reply\n[SCENE OVER: deal]") is None
    assert spoken(data_dir, scene) == [] and active(data_dir)["end_reason"] == "user-stop"


def test_stop_does_nothing_when_the_hook_is_already_active(data_dir, tpl, scene):
    assert stop(data_dir, tpl, "reply\n[SCENE OVER: deal]", stop_hook_active=True) is None
    assert spoken(data_dir, scene) == [] and active(data_dir)["status"] == "playing"


@pytest.mark.parametrize("message", [None, 5, ["x"]])
def test_a_missing_or_non_text_message_records_nothing(data_dir, tpl, scene, message):
    assert roleplay.on_stop({"last_assistant_message": message}, data_dir, tpl) is None
    assert roleplay.on_stop({}, data_dir, tpl) is None
    assert spoken(data_dir, scene) == []


# --- a slash message in the middle of a scene ----------------------------------------------------------------

def test_the_reply_to_a_slash_message_is_not_recorded_and_cannot_end_the_scene(data_dir, tpl, scene):
    prompt(data_dir, tpl, "hello")
    stop(data_dir, tpl, "Dana's reply")
    assert prompt(data_dir, tpl, "/status") is None
    assert stop(data_dir, tpl, "Out of character: the scene is on.\n[SCENE OVER: deal]") is None
    assert [(l["speaker"], l["text"]) for l in spoken(data_dir, scene)] == [("user", "hello"), ("partner", "Dana's reply")]
    assert active(data_dir)["status"] == "playing"


def test_after_a_slash_exchange_the_next_user_line_and_reply_are_recorded_again(data_dir, tpl, scene):
    prompt(data_dir, tpl, "one")
    stop(data_dir, tpl, "reply one")
    prompt(data_dir, tpl, "/practice")
    stop(data_dir, tpl, "out of character")
    prompt(data_dir, tpl, "two")
    stop(data_dir, tpl, "reply two")
    assert [l["text"] for l in spoken(data_dir, scene)] == ["one", "reply one", "two", "reply two"]


def test_a_slash_message_then_stop_ends_the_scene_without_a_stray_line(data_dir, tpl, scene):
    prompt(data_dir, tpl, "one")
    stop(data_dir, tpl, "reply one")
    prompt(data_dir, tpl, "/practice")
    stop(data_dir, tpl, "You are in a scene. Type stop to end it.")
    assert context(prompt(data_dir, tpl, "stop")) == "USER STOPPED"
    assert [l["text"] for l in spoken(data_dir, scene)] == ["one", "reply one"]
    assert active(data_dir)["end_reason"] == "user-stop"


def test_a_slash_message_right_after_the_start_gets_no_recorded_reply(data_dir, tpl, scene):
    prompt(data_dir, tpl, "/practice")
    assert stop(data_dir, tpl, "The scene is on.") is None
    assert spoken(data_dir, scene) == []
