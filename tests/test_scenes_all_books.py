"""scene prepare across several ready books: the order of the pool, the grades of all books, waiting
scenes, the focus of each book and the books that are not ready."""
import json

import pytest

from scenework import config, ranking, scene_state, scenes, storage
from scenework.errors import BookError
from tests.book_factory import (FOCUS_TEXT, group, groups_with_scores, make_ranked_book, write_grade_at,
                                write_profile, write_ranking_reply)

A, B = "demo", "other"
EVEN = [(5, 5), (4, 4), (3, 3)]          # scores 10, 8, 6
LOWER = [(5, 4), (4, 3), (3, 2)]         # scores 9, 7, 5


@pytest.fixture
def books(data_dir):
    """Two ready books. The merged order is A c01-01, B c01-01, A c01-02, B c01-02, A c02-01, B c02-01."""
    make_ranked_book(data_dir, A, groups_with_scores(*EVEN))
    make_ranked_book(data_dir, B, groups_with_scores(*LOWER))
    return data_dir


def state_of(data_dir, slug, scene_id):
    return scene_state.load_state(data_dir, slug, scene_id)


def key_of(data_dir, slug, scene_id):
    return json.loads(storage.scene_key_path(data_dir, slug, scene_id).read_text())


def play(data_dir, out):
    """Move a prepared scene out of the waiting statuses, as if it had been played."""
    state = state_of(data_dir, out["book"], out["scene_id"])
    state["status"] = config.SCENE_FINISHED
    scene_state.save_state(data_dir, state)


def waiting_scene(data_dir, slug, card_id, number, status="pending", created=None, focus=None):
    """A scene that waits for its brief (pending) or has an unplayed brief (ready), made at a chosen time."""
    scene_id = f"s2025010{number}-000000-aaaa"
    state = scene_state.create_state(data_dir, slug, scene_id, card_id, "work", "easy")
    scene_state.write_key(data_dir, slug, scene_id, [scenes._find_card(data_dir, slug, card_id)], "work", [], focus)
    state["status"] = status
    if created:
        state["created"] = created
    scene_state.save_state(data_dir, state)
    return scene_id


def make_focus(data_dir, slug, card_ids, text=FOCUS_TEXT):
    storage.write_json_atomic(storage.focus_path(data_dir, slug), {
        "schema_version": 1, "focus": text, "card_ids": list(card_ids)})


# --- the choice of the card ---------------------------------------------------------------------------------

def test_the_first_scene_is_the_best_card_of_any_book(data_dir):
    make_ranked_book(data_dir, A, groups_with_scores((3, 3), (2, 2), (1, 1)))
    make_ranked_book(data_dir, B, groups_with_scores((1, 1), (5, 5), (2, 2)))     # B's c01-02 scores 10
    out = scenes.prepare_scene(data_dir)
    assert out["book"] == B and state_of(data_dir, B, out["scene_id"])["card_id"] == "c01-02"


def test_the_scene_is_stored_in_the_book_of_its_card(books):
    out = scenes.prepare_scene(books)
    assert out["book"] == A
    assert storage.scene_state_path(books, A, out["scene_id"]).is_file()
    assert storage.scene_key_path(books, A, out["scene_id"]).is_file()
    assert scene_state.list_states(books, B) == []
    assert out["key_path"] == str(storage.scene_key_path(books, A, out["scene_id"]).resolve())
    assert out["brief_path"] == str(storage.scene_brief_path(books, A, out["scene_id"]).resolve())
    assert json.loads(storage.pending_brief_path(books).read_text())["brief_path"] == out["brief_path"]


def test_the_key_holds_the_card_of_the_chosen_book(books):
    out = scenes.prepare_scene(books)
    assert key_of(books, A, out["scene_id"])["cards"][0]["id"] == "c01-01"
    [record] = [json.loads(line) for line in storage.checks_log_path(books, A).read_text().splitlines()
                if '"scene_prepared"' in line]
    assert record["scene_id"] == out["scene_id"]


def test_the_next_scene_is_the_next_card_of_the_merged_order(books):
    picked = []
    for _ in range(3):
        out = scenes.prepare_scene(books)
        picked.append((out["book"], state_of(books, out["book"], out["scene_id"])["card_id"]))
        play(books, out)
        scene_state.clear_pending_brief(books, out["book"], out["scene_id"])
    # The last card is skipped for the next candidate. Without grades the cards go in the merged order,
    # so after A c01-01 comes B c01-01 (the same card id in another book is another card).
    assert picked[:2] == [(A, "c01-01"), (B, "c01-01")]


def test_the_last_card_is_found_across_books(data_dir):
    make_ranked_book(data_dir, A, groups_with_scores(*EVEN))
    make_ranked_book(data_dir, B, groups_with_scores((1, 1), (1, 1), (1, 1)))
    first = scenes.prepare_scene(data_dir)
    assert first["book"] == A
    play(data_dir, first)
    scene_state.clear_pending_brief(data_dir, A, first["scene_id"])
    second = scenes.prepare_scene(data_dir)
    assert (second["book"], state_of(data_dir, A, second["scene_id"])["card_id"]) == (A, "c01-02")


def test_grades_of_all_books_count_for_the_repeat_gap(books):
    # A c01-01 is weak. One graded scene of book A and one of book B came after it, so it is due.
    write_grade_at(books, A, "s20260101-000001-aaaa", "c01-01", 0, "2026-01-01T10:00:00+00:00")
    write_grade_at(books, B, "s20260101-000002-bbbb", "c01-02", 3, "2026-01-01T11:00:00+00:00")
    write_grade_at(books, A, "s20260101-000003-aaaa", "c02-01", 3, "2026-01-01T12:00:00+00:00")
    out = scenes.prepare_scene(books)
    assert out["book"] == A and state_of(books, A, out["scene_id"])["card_id"] == "c01-01"


def test_a_weak_card_waits_when_the_scenes_after_it_are_too_few(books):
    write_grade_at(books, A, "s20260101-000001-aaaa", "c01-01", 0, "2026-01-01T10:00:00+00:00")
    write_grade_at(books, B, "s20260101-000002-bbbb", "c01-02", 3, "2026-01-01T11:00:00+00:00")
    out = scenes.prepare_scene(books)
    assert (out["book"], state_of(books, out["book"], out["scene_id"])["card_id"]) == (B, "c01-01")


def test_a_grade_of_one_book_does_not_count_for_the_same_card_id_in_another(books):
    write_grade_at(books, A, "s20260101-000001-aaaa", "c01-01", 3, "2026-01-01T10:00:00+00:00")
    out = scenes.prepare_scene(books)
    assert (out["book"], state_of(books, out["book"], out["scene_id"])["card_id"]) == (B, "c01-01")


def test_the_difficulty_comes_from_the_grades_of_the_cards_own_book(books):
    write_grade_at(books, A, "s20260101-000001-aaaa", "c01-01", 3, "2026-01-01T10:00:00+00:00")
    write_grade_at(books, A, "s20260101-000002-aaaa", "c01-01", 3, "2026-01-01T11:00:00+00:00")
    # A c01-01 is at "hard" now and B c01-01 has no grade, so B c01-01 is the first ungraded card at "easy".
    out = scenes.prepare_scene(books)
    assert out["book"] == B and out["difficulty"] == "easy"
    play(books, out)
    scene_state.clear_pending_brief(books, B, out["scene_id"])
    # With every other card graded, A c01-01 is picked at its own level.
    for number, (slug, card_id) in enumerate([(A, "c01-02"), (A, "c02-01"), (B, "c01-02"), (B, "c02-01")], start=3):
        write_grade_at(books, slug, f"s2026010{number}-000001-aaaa", card_id, 2, f"2026-01-0{number}T10:00:00+00:00")
    write_grade_at(books, B, "s20260108-000001-bbbb", "c01-01", 2, "2026-01-08T10:00:00+00:00")
    out = scenes.prepare_scene(books)
    assert out["book"] == A and state_of(books, A, out["scene_id"])["card_id"] == "c01-01"
    assert out["difficulty"] == "hard"


def test_the_setting_tie_avoids_the_setting_of_the_newest_scene_of_any_book(books):
    # The newest scene (in book B) was in "work"; A c01-01 has no scene, so the tie avoids "work".
    write_grade_at(books, B, "s20260101-000001-bbbb", "c02-01", None, "2026-01-01T10:00:00+00:00",
                   setting="work", record_type="ungraded")
    out = scenes.prepare_scene(books)
    assert out["book"] == A and state_of(books, A, out["scene_id"])["setting"] == "daily_life"


def test_the_setting_of_an_older_scene_in_another_book_does_not_decide(books):
    write_grade_at(books, B, "s20260101-000001-bbbb", "c02-01", None, "2026-01-01T10:00:00+00:00",
                   setting="work", record_type="ungraded")
    write_grade_at(books, A, "s20260101-000002-aaaa", "c02-01", None, "2026-01-01T11:00:00+00:00",
                   setting="daily_life", record_type="ungraded")
    out = scenes.prepare_scene(books)
    assert state_of(books, out["book"], out["scene_id"])["setting"] == "work"


# --- books that are not ready ---------------------------------------------------------------------------------

def test_not_ready_lists_the_books_left_out(books):
    assert scenes.prepare_scene(books)["not_ready"] == []
    scene_state.clear_pending_brief(books, A, scene_state.read_pending_brief(books)["scene_id"])
    make_ranked_book(books, "zeta")
    storage.ranking_path(books, "zeta").unlink()
    out = scenes.prepare_scene(books)
    assert out["not_ready"] == ["zeta"] and out["status"] == "pending"


def test_a_book_that_is_not_ready_is_never_chosen(data_dir):
    make_ranked_book(data_dir, A, groups_with_scores((1, 1), (1, 1), (1, 1)))
    make_ranked_book(data_dir, B, groups_with_scores(*EVEN))
    storage.ranking_path(data_dir, B).unlink()
    out = scenes.prepare_scene(data_dir)
    assert out["book"] == A and out["not_ready"] == [B]


def test_no_ready_book_is_a_plain_error(data_dir):
    with pytest.raises(BookError, match="^No book is ready for practice. Type /practice followed by the path of a book.$"):
        scenes.prepare_scene(data_dir)
    make_ranked_book(data_dir, A)
    storage.ranking_path(data_dir, A).unlink()
    with pytest.raises(BookError, match="^No book is ready for practice"):
        scenes.prepare_scene(data_dir)
    assert not storage.pending_brief_path(data_dir).exists()


def test_a_book_whose_cards_changed_after_the_ranking_is_left_out(books):
    path = storage.card_file_paths(books, B)[0]
    cards = storage.read_json(path)
    cards["cards"] = cards["cards"][:1]
    storage.write_json_atomic(path, cards)
    out = scenes.prepare_scene(books)
    assert out["not_ready"] == [B] and out["book"] == A


def test_a_changed_profile_makes_every_ranking_stale(books):
    write_profile(books, {"work": "a different job entirely, with new words", "daily_life": "x y z",
                          "improve": "p q r"})
    with pytest.raises(BookError, match="No book is ready"):
        scenes.prepare_scene(books)


def test_a_book_with_an_empty_ranking_adds_nothing_but_the_others_are_used(books):
    saved = json.loads(storage.ranking_path(books, A).read_text())
    saved["groups"] = []
    storage.write_json_atomic(storage.ranking_path(books, A), saved)
    out = scenes.prepare_scene(books)
    assert out["book"] == B


def test_every_ready_book_with_an_empty_ranking_is_an_error(books):
    for slug in (A, B):
        saved = json.loads(storage.ranking_path(books, slug).read_text())
        saved["groups"] = []
        storage.write_json_atomic(storage.ranking_path(books, slug), saved)
    with pytest.raises(BookError, match="There are no techniques to practise."):
        scenes.prepare_scene(books)


def test_a_scene_in_play_blocks_prepare_for_every_book(books):
    scene_state.write_active(books, "s20260101-000001-aaaa", B)
    with pytest.raises(BookError, match="already in progress"):
        scenes.prepare_scene(books)


# --- waiting scenes ---------------------------------------------------------------------------------------------

def test_a_waiting_scene_of_any_book_is_reused(books):
    scene_id = waiting_scene(books, B, "c01-02", 1, status="ready")
    out = scenes.prepare_scene(books)
    assert out["scene_id"] == scene_id and out["book"] == B and out["status"] == "ready"
    assert len(scene_state.list_states(books, A)) == 0 and len(scene_state.list_states(books, B)) == 1


def test_the_newest_waiting_scene_of_all_books_is_reused(books):
    waiting_scene(books, A, "c01-01", 1, created="2026-01-01T10:00:00+00:00")
    newer = waiting_scene(books, B, "c01-01", 2, created="2026-01-02T10:00:00+00:00")
    older_by_name = waiting_scene(books, A, "c01-02", 3, created="2026-01-01T12:00:00+00:00")
    out = scenes.prepare_scene(books)
    assert out["scene_id"] == newer and out["book"] == B
    assert state_of(books, A, older_by_name)["status"] == "pending"      # fits this call, so it is kept


def test_a_reused_pending_scene_gets_the_pending_brief_file(books):
    scene_id = waiting_scene(books, B, "c01-02", 1)
    out = scenes.prepare_scene(books)
    assert json.loads(storage.pending_brief_path(books).read_text()) == {
        "scene_id": scene_id, "brief_path": out["brief_path"]}


def test_a_waiting_scene_whose_card_left_the_ranking_is_abandoned(books):
    ranking.reset_ranking(books, B)
    # c01-02 and c02-01 become duplicates of c01-01, so only c01-01 is in the pool of B now.
    write_ranking_reply(books, B, 1, [group("c01-01", ["c01-02", "c02-01"], centrality=5, relevance=5)])
    ranking.check_ranking(books, B, 1)
    stale = waiting_scene(books, B, "c02-01", 1, status="ready")
    out = scenes.prepare_scene(books)
    assert state_of(books, B, stale)["status"] == "abandoned" and out["scene_id"] != stale


def test_a_waiting_scene_with_the_same_card_id_in_another_book_is_not_confused(books):
    # The pool is the focus cards of book A only, so a waiting scene of B's c01-01 does not fit.
    waiting = waiting_scene(books, B, "c01-01", 1, status="ready", focus=FOCUS_TEXT)
    make_focus(books, A, ["c01-01"])
    out = scenes.prepare_scene(books, focused=True)
    assert state_of(books, B, waiting)["status"] == "abandoned"
    assert out["book"] == A and out["scene_id"] != waiting


def test_a_waiting_scene_of_a_book_that_is_not_ready_is_left_alone(books):
    waiting = waiting_scene(books, B, "c01-01", 1, status="ready")
    storage.ranking_path(books, B).unlink()
    out = scenes.prepare_scene(books)
    assert out["book"] == A and out["not_ready"] == [B]
    assert state_of(books, B, waiting)["status"] == "ready"


def test_a_waiting_scene_with_another_focus_is_abandoned(books):
    waiting = waiting_scene(books, B, "c01-02", 1, status="ready", focus="an older request")
    out = scenes.prepare_scene(books)
    assert state_of(books, B, waiting)["status"] == "abandoned" and out["scene_id"] != waiting


# --- the focus --------------------------------------------------------------------------------------------------

def test_a_focused_prepare_uses_the_focus_cards_of_every_book_in_the_merged_order(books):
    make_focus(books, A, ["c01-02", "c02-01"])
    make_focus(books, B, ["c01-01", "c01-02"])
    # Merged order of the focus cards: B c01-01 (9), A c01-02 (8), B c01-02 (7), A c02-01 (6).
    out = scenes.prepare_scene(books, focused=True)
    assert out["book"] == B and key_of(books, B, out["scene_id"])["cards"][0]["id"] == "c01-01"
    assert key_of(books, B, out["scene_id"])["focus"] == FOCUS_TEXT


def test_a_focused_prepare_leaves_out_a_book_without_a_focus_file(books):
    make_focus(books, B, ["c02-01"])
    out = scenes.prepare_scene(books, focused=True)
    assert out["book"] == B and key_of(books, B, out["scene_id"])["cards"][0]["id"] == "c02-01"


def test_each_book_puts_its_own_focus_text_in_its_key(books):
    make_focus(books, A, ["c01-01"], text="text for the first book")
    make_focus(books, B, ["c01-01"], text="text for the second book")
    out = scenes.prepare_scene(books, focused=True)
    assert out["book"] == A and key_of(books, A, out["scene_id"])["focus"] == "text for the first book"


def test_every_focus_file_is_superseded_after_a_focused_scene(books):
    make_focus(books, A, ["c01-02"])
    make_focus(books, B, ["c01-01"])
    out = scenes.prepare_scene(books, focused=True)
    for slug in (A, B):
        assert not storage.focus_path(books, slug).exists()
        [old] = (storage.book_dir(books, slug) / "superseded").glob("*focus.json")
        assert json.loads(old.read_text())["focus"] == FOCUS_TEXT
    records = [json.loads(line) for line in storage.checks_log_path(books, B).read_text().splitlines()]
    moved = [r for r in records if r["check"] == "file_superseded"]
    assert moved[-1]["scene_id"] == out["scene_id"] and moved[-1]["reason"] == "the focus was used for the scene"


def test_a_focused_prepare_without_any_focus_file_is_an_error(books):
    with pytest.raises(BookError, match="^There is no focus to practise. Ask for it again.$"):
        scenes.prepare_scene(books, focused=True)
    assert scene_state.list_states(books, A) == [] and scene_state.list_states(books, B) == []


def test_a_focus_file_of_a_book_that_is_not_ready_does_not_count(books):
    make_focus(books, B, ["c01-01"])
    storage.ranking_path(books, B).unlink()
    with pytest.raises(BookError, match="no focus to practise"):
        scenes.prepare_scene(books, focused=True)


def test_a_focus_card_that_left_the_ranking_of_its_book_is_an_error(books):
    make_focus(books, A, ["c01-01"])
    make_focus(books, B, ["c01-02", "c09-09"])
    with pytest.raises(BookError, match="focus does not fit the ranking"):
        scenes.prepare_scene(books, focused=True)


def test_a_damaged_focus_file_is_an_error(books):
    storage.write_json_atomic(storage.focus_path(books, B), {"focus": FOCUS_TEXT})
    with pytest.raises(BookError, match="damaged"):
        scenes.prepare_scene(books, focused=True)


def test_an_unfocused_prepare_moves_a_leftover_focus_file_of_every_book(books):
    make_focus(books, A, ["c01-02"])
    make_focus(books, B, ["c01-02"])
    out = scenes.prepare_scene(books)
    assert key_of(books, A, out["scene_id"])["focus"] is None
    for slug in (A, B):
        assert not storage.focus_path(books, slug).exists()
    records = [json.loads(line) for line in storage.checks_log_path(books, A).read_text().splitlines()]
    assert [r for r in records if r["check"] == "file_superseded"][-1]["reason"] == "the focus was not asked for"


def test_a_second_focused_prepare_needs_a_new_focus(books):
    make_focus(books, A, ["c01-02"])
    scenes.prepare_scene(books, focused=True)
    with pytest.raises(BookError, match="no focus to practise"):
        scenes.prepare_scene(books, focused=True)
