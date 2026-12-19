import json

import pytest

from bookpractice import config, scene_state, scenes, storage
from bookpractice.errors import BookError
from tests.book_factory import make_ranked_book
from tests.scene_factory import prepare_ready_scene, start_playing_scene

SLUG = "demo"


@pytest.fixture
def scene(data_dir):
    make_ranked_book(data_dir, SLUG)
    return start_playing_scene(data_dir, SLUG)


def end(data_dir, reason="deal"):
    scenes.end_scene(data_dir, scene_state.read_active(data_dir), reason)


def test_advance_turn_counts_and_keeps_the_other_fields(data_dir, scene):
    active = scene_state.read_active(data_dir)
    assert scenes.advance_turn(data_dir, active) == 1
    assert scene_state.read_active(data_dir) == {**active, "turn": 1}


def test_end_scene_updates_the_active_file_and_the_state_file_together(data_dir, scene):
    end(data_dir, "walk-away")
    active = scene_state.read_active(data_dir)
    assert active["status"] == "ended" and active["end_reason"] == "walk-away"
    assert scene_state.load_state(data_dir, SLUG, scene)["status"] == "ended"


def test_end_scene_rejects_an_unknown_reason_and_changes_nothing(data_dir, scene):
    with pytest.raises(BookError, match="Unknown end reason"):
        end(data_dir, "bored")
    assert scene_state.read_active(data_dir)["status"] == "playing"


def test_end_scene_twice_is_refused_by_the_transition_table(data_dir, scene):
    end(data_dir)
    with pytest.raises(BookError, match="cannot become ended"):
        end(data_dir)


def test_save_active_rejects_wrong_fields(data_dir, scene):
    with pytest.raises(BookError, match="wrong fields"):
        scene_state.save_active(data_dir, {**scene_state.read_active(data_dir), "extra": 1})
    with pytest.raises(BookError, match="wrong fields"):
        scene_state.save_active(data_dir, {"scene_id": scene})


def test_finish_prints_the_paths_clears_the_active_file_and_sets_finished(data_dir, scene):
    end(data_dir, "deal")
    result = scenes.finish_scene(data_dir, scene)
    assert result == {"scene_id": scene, "end_reason": "deal",
                      "key_path": str(storage.scene_key_path(data_dir, SLUG, scene).resolve()),
                      "brief_path": str(storage.scene_brief_path(data_dir, SLUG, scene).resolve()),
                      "transcript_path": str(storage.scene_transcript_path(data_dir, SLUG, scene).resolve()),
                      "grade_path": str(storage.scene_grade_path(data_dir, SLUG, scene).resolve())}
    assert not storage.active_scene_path(data_dir).exists()
    assert scene_state.load_state(data_dir, SLUG, scene)["status"] == "finished"
    assert not scene_state.scene_in_play(data_dir)


def test_finish_is_refused_while_the_scene_is_playing_and_prints_no_paths(data_dir, scene):
    with pytest.raises(BookError, match="still being played"):
        scenes.finish_scene(data_dir, scene)
    assert storage.active_scene_path(data_dir).exists()


def test_finish_is_refused_for_a_scene_that_is_not_the_active_one(data_dir, scene):
    end(data_dir)
    other = "s20260101-000001-aaaa"
    storage.write_json_atomic(storage.scene_state_path(data_dir, SLUG, other),
                              {**scene_state.load_state(data_dir, SLUG, scene), "scene_id": other})
    with pytest.raises(BookError, match="not the scene in progress"):
        scenes.finish_scene(data_dir, other)


def test_finish_is_refused_when_there_is_no_active_scene(data_dir, scene):
    end(data_dir)
    scenes.finish_scene(data_dir, scene)
    with pytest.raises(BookError, match="not the scene in progress"):
        scenes.finish_scene(data_dir, scene)


def test_finish_is_refused_for_an_unknown_scene(data_dir, scene):
    with pytest.raises(BookError, match="No scene found"):
        scenes.finish_scene(data_dir, "s20260101-000009-ffff")


def test_a_ready_scene_that_was_never_started_cannot_be_finished(data_dir):
    make_ranked_book(data_dir, SLUG)
    ready = prepare_ready_scene(data_dir, SLUG)
    with pytest.raises(BookError, match="not the scene in progress"):
        scenes.finish_scene(data_dir, ready)
