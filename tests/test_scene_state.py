import json
import re

import pytest

from scenework import config, scene_state, storage
from scenework.errors import BookError

SLUG = "demo"
SCENE = "s20260101-000001-aaaa"


def test_a_new_scene_id_has_the_required_form_and_is_random():
    ids = {scene_state.new_scene_id() for _ in range(50)}
    assert all(re.fullmatch(config.SCENE_ID_PATTERN, scene_id) for scene_id in ids)
    assert len(ids) > 1


@pytest.mark.parametrize("bad", ["", "s20260101-000001-AAAA", "s20260101-000001-aaa", "x20260101-000001-aaaa",
                                 "../s20260101-000001-aaaa", None, 5])
def test_an_invalid_scene_id_is_rejected(bad):
    with pytest.raises(BookError, match="scene id is not valid"):
        storage.validate_scene_id(bad)


def test_create_and_load_a_state(data_dir):
    state = scene_state.create_state(data_dir, SLUG, SCENE, "c01-01", "work", "easy")
    assert set(state) == set(config.SCENE_STATE_KEYS)
    assert state["status"] == "pending" and state["brief_attempts"] == 0
    assert scene_state.load_state(data_dir, SLUG, SCENE) == state


def test_a_state_with_an_unknown_status_is_an_error(data_dir):
    state = scene_state.create_state(data_dir, SLUG, SCENE, "c01-01", "work", "easy")
    state["status"] = "sleeping"
    storage.write_json_atomic(storage.scene_state_path(data_dir, SLUG, SCENE), state)
    with pytest.raises(BookError, match="unknown status"):
        scene_state.load_state(data_dir, SLUG, SCENE)


@pytest.mark.parametrize("change", [{"extra": 1}, {"slug": "other"}, {"scene_id": "s20260101-000009-ffff"}])
def test_a_state_with_extra_keys_or_wrong_names_is_damaged(data_dir, change):
    state = scene_state.create_state(data_dir, SLUG, SCENE, "c01-01", "work", "easy")
    storage.write_json_atomic(storage.scene_state_path(data_dir, SLUG, SCENE), {**state, **change})
    with pytest.raises(BookError, match="damaged"):
        scene_state.load_state(data_dir, SLUG, SCENE)


def test_a_state_with_a_missing_key_is_damaged(data_dir):
    state = scene_state.create_state(data_dir, SLUG, SCENE, "c01-01", "work", "easy")
    del state["created"]
    storage.write_json_atomic(storage.scene_state_path(data_dir, SLUG, SCENE), state)
    with pytest.raises(BookError, match="damaged"):
        scene_state.load_state(data_dir, SLUG, SCENE)


ALLOWED = [("pending", "ready"), ("pending", "abandoned"), ("ready", "playing"),
           ("ready", "abandoned"), ("playing", "ended"), ("playing", "abandoned"), ("ended", "finished"),
           ("ended", "abandoned")]


@pytest.mark.parametrize("old,new", ALLOWED)
def test_allowed_transitions_are_saved(data_dir, old, new):
    state = scene_state.create_state(data_dir, SLUG, SCENE, "c01-01", "work", "easy")
    state["status"] = old
    scene_state.transition(data_dir, state, new)
    assert scene_state.load_state(data_dir, SLUG, SCENE)["status"] == new


@pytest.mark.parametrize("old", sorted(config.SCENE_STATUSES))
@pytest.mark.parametrize("new", sorted(config.SCENE_STATUSES))
def test_every_other_transition_is_refused(data_dir, old, new):
    if (old, new) in ALLOWED:
        return
    state = scene_state.create_state(data_dir, SLUG, SCENE, "c01-01", "work", "easy")
    state["status"] = old
    with pytest.raises(BookError, match="cannot become"):
        scene_state.transition(data_dir, state, new)
    assert state["status"] == old


def test_the_table_covers_every_status():
    assert set(scene_state.TRANSITIONS) == set(config.SCENE_STATUSES)


def test_list_states_is_oldest_first(data_dir):
    later = "s20260102-000000-bbbb"
    scene_state.create_state(data_dir, SLUG, later, "c01-02", "work", "easy")
    scene_state.create_state(data_dir, SLUG, SCENE, "c01-01", "work", "easy")
    assert [s["scene_id"] for s in scene_state.list_states(data_dir, SLUG)] == [SCENE, later]
    assert scene_state.list_states(data_dir, "other") == []


def test_key_round_trip_and_strict_keys(data_dir):
    scene_state.write_key(data_dir, SLUG, SCENE, [{"technique": "T"}], "work", ["earlier"])
    key = scene_state.load_key(data_dir, SLUG, SCENE)
    assert key == {"schema_version": 1, "scene_id": SCENE, "cards": [{"technique": "T"}],
                   "setting": "work", "previous_scenes": ["earlier"], "focus": None}
    key["extra"] = 1
    storage.write_json_atomic(storage.scene_key_path(data_dir, SLUG, SCENE), key)
    with pytest.raises(BookError, match="damaged"):
        scene_state.load_key(data_dir, SLUG, SCENE)


def test_key_keeps_the_focus_text(data_dir):
    scene_state.write_key(data_dir, SLUG, SCENE, [{"technique": "T"}], "work", [], "someone pushes back hard")
    assert scene_state.load_key(data_dir, SLUG, SCENE)["focus"] == "someone pushes back hard"


def test_a_key_written_before_the_focus_field_is_read_with_focus_null(data_dir):
    scene_state.write_key(data_dir, SLUG, SCENE, [{"technique": "T"}], "work", ["earlier"])
    path = storage.scene_key_path(data_dir, SLUG, SCENE)
    old = json.loads(path.read_text())
    del old["focus"]
    storage.write_json_atomic(path, old)
    assert scene_state.load_key(data_dir, SLUG, SCENE)["focus"] is None


@pytest.mark.parametrize("focus", ["", "   ", 5, ["x"], True])
def test_a_key_with_a_focus_that_is_not_text_or_null_is_damaged(data_dir, focus):
    scene_state.write_key(data_dir, SLUG, SCENE, [{"technique": "T"}], "work", [], focus)
    with pytest.raises(BookError, match="damaged"):
        scene_state.load_key(data_dir, SLUG, SCENE)


def test_a_key_with_a_missing_field_other_than_focus_is_damaged(data_dir):
    scene_state.write_key(data_dir, SLUG, SCENE, [{"technique": "T"}], "work", [])
    path = storage.scene_key_path(data_dir, SLUG, SCENE)
    saved = json.loads(path.read_text())
    del saved["setting"]
    storage.write_json_atomic(path, saved)
    with pytest.raises(BookError, match="damaged"):
        scene_state.load_key(data_dir, SLUG, SCENE)


def test_a_key_keeps_two_cards_in_order(data_dir):
    scene_state.write_key(data_dir, SLUG, SCENE, [{"id": "a"}, {"id": "b"}], "work", [])
    assert scene_state.load_key(data_dir, SLUG, SCENE)["cards"] == [{"id": "a"}, {"id": "b"}]


@pytest.mark.parametrize("cards", [[], [{"id": "a"}, {"id": "b"}, {"id": "c"}]])
def test_a_key_cannot_be_written_with_no_card_or_three(data_dir, cards):
    with pytest.raises(BookError, match="from 1 to 2 cards"):
        scene_state.write_key(data_dir, SLUG, SCENE, cards, "work", [])
    assert not storage.scene_key_path(data_dir, SLUG, SCENE).exists()


def write_old_key(data_dir, **change):
    """A key as an older version wrote it: one "card", no "cards"."""
    old = {"schema_version": 1, "scene_id": SCENE, "card": {"id": "a", "technique": "T"}, "setting": "work",
           "previous_scenes": [], "focus": None, **change}
    old = {field: value for field, value in old.items() if value is not ...}
    storage.write_json_atomic(storage.scene_key_path(data_dir, SLUG, SCENE), old)


def test_a_key_with_one_card_is_read_as_a_list_of_one_card(data_dir):
    write_old_key(data_dir)
    key = scene_state.load_key(data_dir, SLUG, SCENE)
    assert key["cards"] == [{"id": "a", "technique": "T"}] and "card" not in key


def test_a_key_with_one_card_and_no_focus_field_is_read_with_both_changes(data_dir):
    write_old_key(data_dir, focus=...)
    key = scene_state.load_key(data_dir, SLUG, SCENE)
    assert key["cards"] == [{"id": "a", "technique": "T"}] and key["focus"] is None


def test_a_key_with_both_card_and_cards_is_damaged(data_dir):
    write_old_key(data_dir, cards=[{"id": "b"}])
    with pytest.raises(BookError, match="damaged"):
        scene_state.load_key(data_dir, SLUG, SCENE)


@pytest.mark.parametrize("cards", [[], "x", [{"id": "a"}, {"id": "b"}, {"id": "c"}], ["a"], None])
def test_a_key_with_cards_that_are_not_one_or_two_cards_is_damaged(data_dir, cards):
    scene_state.write_key(data_dir, SLUG, SCENE, [{"id": "a"}], "work", [])
    path = storage.scene_key_path(data_dir, SLUG, SCENE)
    saved = json.loads(path.read_text())
    saved["cards"] = cards
    storage.write_json_atomic(path, saved)
    with pytest.raises(BookError, match="damaged"):
        scene_state.load_key(data_dir, SLUG, SCENE)


def pending_file(data_dir, **change):
    """Write pending_brief.json for SCENE of book demo, with optional changes to its content."""
    brief = storage.scene_brief_path(data_dir, SLUG, SCENE).resolve()
    content = {"scene_id": SCENE, "brief_path": str(brief), **change}
    storage.write_json_atomic(storage.pending_brief_path(data_dir), content)
    return brief


def test_pending_brief_round_trip(data_dir):
    brief = storage.scene_brief_path(data_dir, SLUG, SCENE).resolve()
    assert scene_state.read_pending_brief(data_dir) is None
    scene_state.write_pending_brief(data_dir, SCENE, brief)
    assert scene_state.read_pending_brief(data_dir) == {"scene_id": SCENE, "brief_path": str(brief)}


def test_pending_brief_is_cleared_only_for_its_own_scene(data_dir):
    pending_file(data_dir)
    scene_state.clear_pending_brief(data_dir, SLUG, "s20260101-000009-ffff")
    assert storage.pending_brief_path(data_dir).is_file()
    scene_state.clear_pending_brief(data_dir, SLUG, SCENE)
    assert not storage.pending_brief_path(data_dir).exists()
    scene_state.clear_pending_brief(data_dir, SLUG, SCENE)      # nothing to clear: no error


@pytest.mark.parametrize("content", [
    {"scene_id": SCENE},                                               # missing key
    {"scene_id": SCENE, "brief_path": "/x", "extra": 1},               # extra key
    {"scene_id": 5, "brief_path": "/x"},                               # not text
    {"scene_id": SCENE, "brief_path": ["/x"]},
])
def test_pending_brief_needs_exactly_its_two_text_keys(data_dir, content):
    storage.write_json_atomic(storage.pending_brief_path(data_dir), content)
    with pytest.raises(BookError, match="damaged"):
        scene_state.read_pending_brief(data_dir)


@pytest.mark.parametrize("make_path", [
    lambda d: "relative/s20260101-000001-aaaa.brief.json",
    lambda d: "/etc/passwd",
    lambda d: str(d.resolve() / "profile.json"),
    lambda d: str(d.resolve() / "books/demo/scenes/other.brief.json"),
    lambda d: str(d.resolve() / "books/demo/scenes/s20260101-000009-ffff.brief.json"),   # another scene
    lambda d: str(d.resolve() / "books/demo/scenes/s20260101-000001-aaaa.key.json"),
    lambda d: str(d.resolve() / "books/demo/cards/s20260101-000001-aaaa.brief.json"),
    lambda d: str(d.resolve() / "books/demo/scenes/../scenes/s20260101-000001-aaaa.brief.json"),
    lambda d: str(d.resolve() / "books/../books/demo/scenes/s20260101-000001-aaaa.brief.json"),
    lambda d: str(d.resolve() / "books/Demo/scenes/s20260101-000001-aaaa.brief.json"),     # not a slug
    lambda d: str(d.resolve() / "books/demo/x/scenes/s20260101-000001-aaaa.brief.json"),
    lambda d: str(d.resolve().parent / "other/books/demo/scenes/s20260101-000001-aaaa.brief.json"),
    lambda d: "",
    lambda d: "/",
])
def test_pending_brief_path_must_be_the_scenes_brief_file_of_that_scene(data_dir, make_path):
    pending_file(data_dir, brief_path=make_path(data_dir))
    with pytest.raises(BookError):
        scene_state.read_pending_brief(data_dir)


def test_pending_brief_with_an_invalid_scene_id_is_an_error(data_dir):
    pending_file(data_dir, scene_id="../x")
    with pytest.raises(BookError, match="scene id is not valid"):
        scene_state.read_pending_brief(data_dir)


@pytest.mark.parametrize("content", [
    "{broken",
    json.dumps({"scene_id": SCENE}),
    json.dumps({"scene_id": SCENE, "brief_path": "/etc/passwd"}),
    json.dumps([1]),
])
def test_clearing_a_damaged_pending_brief_supersedes_it_and_logs_it(data_dir, content):
    storage.pending_brief_path(data_dir).parent.mkdir(parents=True, exist_ok=True)
    storage.pending_brief_path(data_dir).write_text(content)
    scene_state.clear_pending_brief(data_dir, SLUG, SCENE)
    assert not storage.pending_brief_path(data_dir).exists()
    [kept] = list((data_dir / "superseded").glob("*pending_brief.json"))
    assert kept.read_text() == content
    [record] = [json.loads(line) for line in storage.checks_log_path(data_dir, SLUG).read_text().splitlines()]
    assert record["check"] == "file_superseded" and record["scene_id"] == SCENE
    assert record["old_path"] == str(storage.pending_brief_path(data_dir)) and record["new_path"] == str(kept)


def test_scene_in_play(data_dir):
    data_dir.mkdir(parents=True)
    assert not scene_state.scene_in_play(data_dir)
    (data_dir / "pending_brief.json").write_text("{}")
    assert scene_state.scene_in_play(data_dir)
    (data_dir / "pending_brief.json").unlink()
    (data_dir / "active_scene.json").write_text("{}")
    assert scene_state.scene_in_play(data_dir)


def test_clear_active_only_for_its_own_scene(data_dir):
    scene_state.write_active(data_dir, SCENE, SLUG)
    scene_state.clear_active(data_dir, "s20260101-000009-ffff")
    assert storage.active_scene_path(data_dir).is_file()
    scene_state.clear_active(data_dir, SCENE)
    assert not storage.active_scene_path(data_dir).exists()
    scene_state.clear_active(data_dir, SCENE)             # nothing to clear: no error


def test_every_status_change_is_logged_to_checks(data_dir):
    state = scene_state.create_state(data_dir, SLUG, SCENE, "c01-01", "work", "easy")
    scene_state.transition(data_dir, state, "ready")
    scene_state.transition(data_dir, state, "playing")
    with pytest.raises(BookError):
        scene_state.transition(data_dir, state, "pending")
    records = [json.loads(line) for line in storage.checks_log_path(data_dir, SLUG).read_text().splitlines()]
    assert [(r["check"], r["scene_id"], r["from"], r["to"]) for r in records] == [
        ("scene_status", SCENE, "pending", "ready"), ("scene_status", SCENE, "ready", "playing")]
    assert all("time" in r for r in records)


def test_read_active_none_and_strict_keys(data_dir):
    assert scene_state.read_active(data_dir) is None
    scene_state.write_active(data_dir, SCENE, SLUG)
    assert scene_state.read_active(data_dir) == {"scene_id": SCENE, "slug": SLUG, "turn": 0,
                                                 "status": "playing", "end_reason": None,
                                                 "session_id": None}
    storage.active_scene_path(data_dir).write_text(json.dumps({"scene_id": SCENE}))
    with pytest.raises(BookError, match="damaged"):
        scene_state.read_active(data_dir)


def test_find_scene_book(data_dir):
    scene_state.create_state(data_dir, "demo", SCENE, "c01-01", "work", "easy")
    assert storage.find_scene_book(data_dir, SCENE) == "demo"
    with pytest.raises(BookError, match="No scene found"):
        storage.find_scene_book(data_dir, "s20260101-000009-ffff")
    with pytest.raises(BookError, match="not valid"):
        storage.find_scene_book(data_dir, "../..")


# --- difficulty ----------------------------------------------------------------------------------------------

def test_a_new_state_holds_its_difficulty(data_dir):
    state = scene_state.create_state(data_dir, SLUG, SCENE, "c01-01", "work", "hard")
    assert state["difficulty"] == "hard"
    assert scene_state.load_state(data_dir, SLUG, SCENE)["difficulty"] == "hard"


@pytest.mark.parametrize("bad", ["brutal", "", None, 2, "Easy"])
def test_a_new_state_with_an_unknown_difficulty_is_rejected(data_dir, bad):
    with pytest.raises(BookError, match="difficulty must be one of"):
        scene_state.create_state(data_dir, SLUG, SCENE, "c01-01", "work", bad)
    assert not storage.scene_state_path(data_dir, SLUG, SCENE).exists()


def test_an_old_state_without_the_field_is_read_with_difficulty_null(data_dir):
    state = scene_state.create_state(data_dir, SLUG, SCENE, "c01-01", "work", "easy")
    del state["difficulty"]
    storage.write_json_atomic(storage.scene_state_path(data_dir, SLUG, SCENE), state)
    assert scene_state.load_state(data_dir, SLUG, SCENE)["difficulty"] is None


def test_an_old_state_keeps_null_when_it_is_saved_again(data_dir):
    state = scene_state.create_state(data_dir, SLUG, SCENE, "c01-01", "work", "easy")
    del state["difficulty"]
    storage.write_json_atomic(storage.scene_state_path(data_dir, SLUG, SCENE), state)
    scene_state.transition(data_dir, scene_state.load_state(data_dir, SLUG, SCENE), "ready")
    loaded = scene_state.load_state(data_dir, SLUG, SCENE)
    assert loaded["difficulty"] is None and loaded["status"] == "ready"


@pytest.mark.parametrize("bad", ["brutal", "", 3, ["easy"]])
def test_a_state_with_an_unknown_difficulty_is_damaged(data_dir, bad):
    state = scene_state.create_state(data_dir, SLUG, SCENE, "c01-01", "work", "easy")
    storage.write_json_atomic(storage.scene_state_path(data_dir, SLUG, SCENE), {**state, "difficulty": bad})
    with pytest.raises(BookError, match="damaged"):
        scene_state.load_state(data_dir, SLUG, SCENE)
