import json

import pytest

from scenework import config, practice_pool, scene_state, storage
from scenework.errors import BookError
from tests.book_factory import groups_with_scores, make_ranked_book, write_grade_at

A, B = "demo", "other"


def two_books(data_dir, scores_a, scores_b):
    """Two ready books whose three cards have the given (centrality, relevance) pairs."""
    make_ranked_book(data_dir, A, groups_with_scores(*scores_a))
    make_ranked_book(data_dir, B, groups_with_scores(*scores_b))
    return data_dir


# --- merged_pool -------------------------------------------------------------------------------------------

def test_a_single_book_keeps_its_own_order(data_dir):
    make_ranked_book(data_dir, A)
    assert practice_pool.merged_pool(data_dir, [A]) == [(A, "c01-01"), (A, "c01-02"), (A, "c02-01")]


def test_the_pool_sorts_by_score_and_interleaves_the_books(data_dir):
    # demo scores 10, 8, 6; other scores 9, 7, 5. The merged order alternates by score.
    two_books(data_dir, [(5, 5), (4, 4), (3, 3)], [(5, 4), (4, 3), (3, 2)])
    assert practice_pool.merged_pool(data_dir, [A, B]) == [
        (A, "c01-01"), (B, "c01-01"), (A, "c01-02"), (B, "c01-02"), (A, "c02-01"), (B, "c02-01")]


def test_equal_scores_go_to_the_higher_relevance(data_dir):
    # Both first cards score 8; other's has relevance 5, demo's has relevance 3. The rest score less.
    two_books(data_dir, [(5, 3), (1, 1), (1, 1)], [(3, 5), (1, 1), (1, 1)])
    assert practice_pool.merged_pool(data_dir, [A, B])[:2] == [(B, "c01-01"), (A, "c01-01")]


def test_equal_score_and_relevance_go_to_the_card_that_is_earlier_in_its_own_book(data_dir):
    # demo: c01-01 (10), then c01-02 and c02-01 both (4, 4) at positions 1 and 2.
    # other: c01-01 (4, 4) at position 0. All three have score 8 and relevance 4.
    two_books(data_dir, [(5, 5), (4, 4), (4, 4)], [(4, 4), (3, 3), (2, 2)])
    assert practice_pool.merged_pool(data_dir, [A, B])[:4] == [
        (A, "c01-01"), (B, "c01-01"), (A, "c01-02"), (A, "c02-01")]


def test_a_full_tie_goes_to_the_slug(data_dir):
    two_books(data_dir, [(5, 5), (4, 4), (3, 3)], [(5, 5), (4, 4), (3, 3)])
    # The books are listed in the opposite order of their slugs, so the slug decides, not the list.
    assert practice_pool.merged_pool(data_dir, [B, A]) == [
        (A, "c01-01"), (B, "c01-01"), (A, "c01-02"), (B, "c01-02"), (A, "c02-01"), (B, "c02-01")]


def test_allowed_keeps_only_the_named_cards_and_leaves_out_other_books(data_dir):
    two_books(data_dir, [(5, 5), (4, 4), (3, 3)], [(5, 4), (4, 3), (3, 2)])
    pool = practice_pool.merged_pool(data_dir, [A, B], {B: {"c01-02", "c02-01"}})
    assert pool == [(B, "c01-02"), (B, "c02-01")]
    assert practice_pool.merged_pool(data_dir, [A, B], {}) == []


def test_a_ranking_group_without_a_score_is_a_damaged_file(data_dir):
    make_ranked_book(data_dir, A)
    saved = json.loads(storage.ranking_path(data_dir, A).read_text())
    del saved["groups"][0]["score"]
    storage.write_json_atomic(storage.ranking_path(data_dir, A), saved)
    with pytest.raises(BookError, match="damaged"):
        practice_pool.merged_pool(data_dir, [A])


# --- merged grades and practised scenes ----------------------------------------------------------------------

def test_grades_are_merged_oldest_first_and_name_the_card_by_book_and_id(data_dir):
    two_books(data_dir, [(5, 5), (4, 4), (3, 3)], [(5, 5), (4, 4), (3, 3)])
    write_grade_at(data_dir, A, "s20260101-000001-aaaa", "c01-01", 3, "2026-01-01T10:00:00+00:00")
    write_grade_at(data_dir, B, "s20260101-000002-bbbb", "c01-01", 1, "2026-01-01T09:00:00+00:00")
    write_grade_at(data_dir, A, "s20260101-000003-aaaa", "c01-02", 2, "2026-01-01T11:00:00+00:00")
    grades = practice_pool.merged_grades(data_dir, [A, B])
    assert [(g["card_id"], g["score"]) for g in grades] == [((B, "c01-01"), 1), ((A, "c01-01"), 3), ((A, "c01-02"), 2)]


def test_grades_with_the_same_time_keep_the_book_order(data_dir):
    two_books(data_dir, [(5, 5), (4, 4), (3, 3)], [(5, 5), (4, 4), (3, 3)])
    write_grade_at(data_dir, B, "s20260101-000001-bbbb", "c01-01", 1, "2026-01-01T10:00:00+00:00")
    write_grade_at(data_dir, A, "s20260101-000002-aaaa", "c01-01", 2, "2026-01-01T10:00:00+00:00")
    assert [g["card_id"][0] for g in practice_pool.merged_grades(data_dir, [A, B])] == [A, B]
    assert [g["card_id"][0] for g in practice_pool.merged_grades(data_dir, [B, A])] == [B, A]


def test_a_book_without_history_adds_no_grades(data_dir):
    two_books(data_dir, [(5, 5), (4, 4), (3, 3)], [(5, 5), (4, 4), (3, 3)])
    write_grade_at(data_dir, B, "s20260101-000001-bbbb", "c01-01", 2, "2026-01-01T10:00:00+00:00")
    assert len(practice_pool.merged_grades(data_dir, [A, B])) == 1
    assert practice_pool.merged_grades(data_dir, [A]) == []


def test_practised_scenes_include_ungraded_ones_and_are_merged_by_time(data_dir):
    two_books(data_dir, [(5, 5), (4, 4), (3, 3)], [(5, 5), (4, 4), (3, 3)])
    write_grade_at(data_dir, A, "s20260101-000001-aaaa", "c01-01", 3, "2026-01-01T10:00:00+00:00", setting="work")
    write_grade_at(data_dir, B, "s20260101-000002-bbbb", "c01-02", None, "2026-01-01T12:00:00+00:00",
                   setting="daily_life", record_type="ungraded")
    scenes = practice_pool.merged_practised(data_dir, [A, B])
    assert [(s["card_id"], s["setting"]) for s in scenes] == [((A, "c01-01"), "work"), ((B, "c01-02"), "daily_life")]


# --- last card -----------------------------------------------------------------------------------------------

def state(slug, card_id, created, status="finished"):
    return {"slug": slug, "card_id": card_id, "created": created, "status": status}


def test_the_last_card_is_the_newest_scene_of_any_book():
    states = {A: [state(A, "c01-01", "2026-01-01T10:00:00+00:00")],
              B: [state(B, "c01-02", "2026-01-01T11:00:00+00:00")]}
    assert practice_pool.last_card(states) == (B, "c01-02")


def test_the_last_card_skips_abandoned_scenes():
    states = {A: [state(A, "c01-01", "2026-01-01T10:00:00+00:00")],
              B: [state(B, "c01-02", "2026-01-01T11:00:00+00:00", status=config.SCENE_ABANDONED)]}
    assert practice_pool.last_card(states) == (A, "c01-01")


def test_the_last_card_of_equal_times_is_the_later_one_in_the_book_order():
    states = {A: [state(A, "c01-01", "2026-01-01T10:00:00+00:00")],
              B: [state(B, "c01-02", "2026-01-01T10:00:00+00:00")]}
    assert practice_pool.last_card(states) == (B, "c01-02")


def test_no_scene_or_only_abandoned_scenes_give_no_last_card():
    assert practice_pool.last_card({A: [], B: []}) is None
    assert practice_pool.last_card({A: [state(A, "c01-01", "2026-01-01T10:00:00+00:00", "abandoned")]}) is None


def test_read_all_states_lists_each_book(data_dir):
    two_books(data_dir, [(5, 5), (4, 4), (3, 3)], [(5, 5), (4, 4), (3, 3)])
    scene_state.create_state(data_dir, B, "s20260101-000001-bbbb", "c01-01", "work", "easy")
    result = practice_pool.read_all_states(data_dir, [A, B])
    assert result[A] == [] and [s["scene_id"] for s in result[B]] == ["s20260101-000001-bbbb"]
