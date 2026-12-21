import json

import pytest

from scenework import config, scene_state, scenes, storage, transcript, voice_lines
from scenework.errors import BookError
from tests.book_factory import good_brief, make_ranked_book
from tests.scene_factory import start_playing_scene

SLUG = "demo"


@pytest.fixture
def scene(data_dir):
    make_ranked_book(data_dir, SLUG)
    return start_playing_scene(data_dir, SLUG)


def add(data_dir, scene_id, speaker, text, turn=1):
    transcript.append_line(data_dir, SLUG, scene_id, speaker, turn, text)


def spoken_state(data_dir):
    return json.loads(storage.spoken_state_path(data_dir).read_text())


def test_there_is_nothing_to_speak_without_an_active_scene(data_dir):
    assert voice_lines.take_unspoken_partner_line(data_dir, {}) is None


def test_the_opening_line_is_spoken_once(data_dir, scene):
    assert voice_lines.take_unspoken_partner_line(data_dir, {}) == good_brief(scene)["opening_line"]
    assert spoken_state(data_dir) == {"scene_id": scene, "lines": 1}
    assert voice_lines.take_unspoken_partner_line(data_dir, {}) is None


def test_a_new_partner_reply_is_spoken(data_dir, scene):
    voice_lines.take_unspoken_partner_line(data_dir, {})
    add(data_dir, scene, "user", "What is the deadline?")
    assert voice_lines.take_unspoken_partner_line(data_dir, {}) is None       # the last line is the user's
    add(data_dir, scene, "partner", "Friday, no later.")
    assert voice_lines.take_unspoken_partner_line(data_dir, {}) == "Friday, no later."
    assert spoken_state(data_dir)["lines"] == 3


def test_a_user_line_is_never_spoken_and_does_not_change_the_state(data_dir, scene):
    voice_lines.take_unspoken_partner_line(data_dir, {})
    add(data_dir, scene, "user", "Hello")
    voice_lines.take_unspoken_partner_line(data_dir, {})
    assert spoken_state(data_dir)["lines"] == 1


def test_state_of_another_scene_counts_as_nothing_spoken(data_dir, scene):
    storage.voices_dir(data_dir).mkdir(parents=True)
    storage.spoken_state_path(data_dir).write_text(json.dumps({"scene_id": "s20200101-000000-aaaa", "lines": 9}))
    assert voice_lines.take_unspoken_partner_line(data_dir, {}) == good_brief(scene)["opening_line"]
    assert spoken_state(data_dir) == {"scene_id": scene, "lines": 1}


@pytest.mark.parametrize("state", ["not json", "[]", "{}", '{"scene_id": "s", "lines": "1"}',
                                   '{"scene_id": "s", "lines": true}', '{"scene_id": "s", "lines": -1}',
                                   '{"scene_id": 5, "lines": 1}', '{"scene_id": "s", "lines": 1, "x": 1}'])
def test_a_damaged_state_file_raises(data_dir, scene, state):
    storage.voices_dir(data_dir).mkdir(parents=True)
    storage.spoken_state_path(data_dir).write_text(state)
    with pytest.raises(BookError, match="damaged"):
        voice_lines.take_unspoken_partner_line(data_dir, {})


@pytest.mark.parametrize("status", [config.SCENE_PLAYING, config.SCENE_ENDED])
def test_a_playing_or_just_ended_scene_is_spoken(data_dir, scene, status):
    if status == config.SCENE_ENDED:
        scenes.end_scene(data_dir, scene_state.read_active(data_dir), config.END_REASON_DEAL)
    assert voice_lines.take_unspoken_partner_line(data_dir, {}) is not None


def test_an_ended_scene_does_not_repeat_a_spoken_line(data_dir, scene):
    voice_lines.take_unspoken_partner_line(data_dir, {})
    scenes.end_scene(data_dir, scene_state.read_active(data_dir), config.END_REASON_USER_STOP)
    assert voice_lines.take_unspoken_partner_line(data_dir, {}) is None


def test_a_scene_that_is_not_being_played_is_not_spoken(data_dir, scene):
    active = scene_state.read_active(data_dir)
    scene_state.save_active(data_dir, {**active, "status": config.SCENE_READY})
    assert voice_lines.take_unspoken_partner_line(data_dir, {}) is None
    assert not storage.spoken_state_path(data_dir).exists()


def test_a_missing_transcript_raises(data_dir, scene):
    storage.scene_transcript_path(data_dir, SLUG, scene).unlink()
    with pytest.raises(BookError, match="no transcript"):
        voice_lines.take_unspoken_partner_line(data_dir, {})


def test_the_line_is_counted_before_it_is_returned(data_dir, scene):
    """If starting the speech fails after this call, the same line is not spoken again."""
    voice_lines.take_unspoken_partner_line(data_dir, {})
    assert spoken_state(data_dir)["lines"] == 1
