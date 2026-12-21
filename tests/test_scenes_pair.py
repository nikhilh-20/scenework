"""scene prepare when a scene practises two related techniques: when it pairs, with which card, and what the
key, the state file and the log hold."""
import json

import pytest

from scenework import config, scene_state, scenes, storage
from tests.book_factory import (FOCUS_TEXT, group, groups_with_scores, make_ranked_book, write_grade_at,
                                write_ranking_reply)

A, B = "demo", "other"


def scene_id(number):
    return f"s20260101-{number:06d}-aaaa"


def time_of(number):
    return f"2026-01-01T10:{number:02d}:00+00:00"


def related_groups(c01_01_related=("c01-02", "c02-01"), **overrides):
    """Groups where c01-01 is the best card and lists related cards; c01-02 and c02-01 follow."""
    return [group("c01-01", related=c01_01_related, centrality=5, relevance=5),
            group("c01-02", centrality=4, relevance=4),
            group("c02-01", centrality=3, relevance=3)]


def graded(data_dir, number, card, score, slug=A, record_type="grade"):
    write_grade_at(data_dir, slug, scene_id(number), card, score, time_of(number), record_type=record_type)


def grade_all_cards(data_dir, scores=(3, 2, 3), slug=A, start=1):
    """Three single-card graded scenes, oldest first: c01-01, c01-02, c02-01. So c01-01 is the card practised
    longest ago, and nothing is weak at the default scores."""
    for number, (card, score) in enumerate(zip(("c01-01", "c01-02", "c02-01"), scores), start=start):
        graded(data_dir, number, card, score, slug)


def key_of(data_dir, out, slug=A):
    return json.loads(storage.scene_key_path(data_dir, slug, out["scene_id"]).read_text())


@pytest.fixture
def book(data_dir):
    make_ranked_book(data_dir, A, related_groups())
    return data_dir


def test_after_enough_graded_scenes_the_key_holds_the_main_card_and_the_weakest_related_card(book):
    grade_all_cards(book, (3, 2, 3))
    out = scenes.prepare_scene(book)
    key = key_of(book, out)
    assert [card["id"] for card in key["cards"]] == ["c01-01", "c01-02"]       # c01-02 has the lower mean (2 < 3)


def test_the_state_file_names_the_main_card_only(book):
    grade_all_cards(book)
    out = scenes.prepare_scene(book)
    state = scene_state.load_state(book, A, out["scene_id"])
    assert state["card_id"] == "c01-01" and set(state) == config.SCENE_STATE_KEYS


def test_the_printed_result_does_not_change_for_a_pair_scene(book):
    grade_all_cards(book)
    out = scenes.prepare_scene(book)
    assert set(out) == {"scene_id", "book", "key_path", "brief_path", "status", "difficulty", "not_ready"}
    assert "c01-02" not in json.dumps(out)


def test_the_second_card_is_the_related_card_with_the_lowest_recent_mean(book):
    grade_all_cards(book, (3, 3, 1))                 # c02-01 now has the lowest mean among the related cards
    graded(book, 4, "c02-01", 2)                     # c02-01 recovers a bit: mean (1+2)/2 = 1.5; still < 3
    out = scenes.prepare_scene(book)
    assert [card["id"] for card in key_of(book, out)["cards"]] == ["c01-01", "c02-01"]


def test_the_scene_has_the_easier_level_of_its_two_cards(book):
    grade_all_cards(book, (3, 2, 3))       # c01-01 has a 3 (level firm); c01-02 has a 2 (level easy)
    out = scenes.prepare_scene(book)
    assert out["difficulty"] == "easy"
    assert scene_state.load_state(book, A, out["scene_id"])["difficulty"] == "easy"


def test_both_cards_at_a_higher_level_give_that_level(book):
    # c01-01: 3, 3 -> hard. c01-02: 3, 3 -> hard. c02-01: 3 -> firm. The main card is c01-01 (practised longest
    # ago); c01-02 and c02-01 tie on their mean, so the one higher in the pool, c01-02, is the second card.
    for number, (card, score) in enumerate([("c01-01", 3), ("c01-02", 3), ("c01-01", 3), ("c01-02", 3),
                                            ("c02-01", 3)], start=1):
        graded(book, number, card, score)
    out = scenes.prepare_scene(book)
    assert [card["id"] for card in key_of(book, out)["cards"]] == ["c01-01", "c01-02"]
    assert out["difficulty"] == "hard"


def test_the_scene_prepared_log_names_both_cards(book):
    grade_all_cards(book)
    out = scenes.prepare_scene(book)
    path = storage.checks_log_path(book, A)
    [record] = [r for r in map(json.loads, path.read_text().splitlines())
                if r["check"] == "scene_prepared" and r["scene_id"] == out["scene_id"]]
    assert record["card_id"] == "c01-01" and record["card_ids"] == ["c01-01", "c01-02"]


# --- when it does not pair ---------------------------------------------------------------------------------------

def test_a_single_card_scene_when_the_main_card_has_no_grade(book):
    out = scenes.prepare_scene(book)
    assert [card["id"] for card in key_of(book, out)["cards"]] == ["c01-01"]


def test_a_single_card_scene_when_fewer_graded_scenes_than_the_gap_happened(book):
    for number in range(1, config.PAIR_SCENE_GAP):
        graded(book, number, "c01-01" if number == 1 else "c01-02", 1)
    out = scenes.prepare_scene(book)
    assert len(key_of(book, out)["cards"]) == 1


def test_a_single_card_scene_when_the_main_card_is_ungraded_even_after_the_gap(book):
    # c01-01 is ungraded: it is the main card (tier 2), but it has no grade, so there is no pair.
    graded(book, 1, "c01-02", 3)
    graded(book, 2, "c02-01", 3)
    graded(book, 3, "c01-02", 3)
    out = scenes.prepare_scene(book)
    assert [card["id"] for card in key_of(book, out)["cards"]] == ["c01-01"]


def test_a_single_card_scene_when_no_related_card_has_a_grade(data_dir):
    make_ranked_book(data_dir, A, related_groups(c01_01_related=("c01-02",)))
    # c01-01 is weak and due, so it is the main card; its only related card c01-02 has never been graded.
    graded(data_dir, 1, "c01-01", 1)
    graded(data_dir, 2, "c02-01", 3)
    graded(data_dir, 3, "c02-01", 3)
    out = scenes.prepare_scene(data_dir)
    assert [card["id"] for card in key_of(data_dir, out)["cards"]] == ["c01-01"]


def test_a_single_card_scene_when_the_card_has_no_related_cards(data_dir):
    make_ranked_book(data_dir, A, related_groups(c01_01_related=()))
    grade_all_cards(data_dir)
    out = scenes.prepare_scene(data_dir)
    assert [card["id"] for card in key_of(data_dir, out)["cards"]] == ["c01-01"]


def test_the_scene_after_a_pair_scene_is_single_until_the_gap_has_passed(book):
    grade_all_cards(book)
    graded(book, 4, "c01-01", 3)
    graded(book, 4, "c01-02", 3)                      # scene 4 practised two cards
    graded(book, 5, "c02-01", 3)
    graded(book, 6, "c02-01", 3)                      # two graded scenes since the pair scene
    out = scenes.prepare_scene(book)
    assert len(key_of(book, out)["cards"]) == 1


def test_the_scene_pairs_again_once_the_gap_has_passed_since_the_last_pair_scene(book):
    grade_all_cards(book)
    graded(book, 4, "c01-01", 3)
    graded(book, 4, "c01-02", 3)
    for number in (5, 6, 7):
        graded(book, number, "c02-01", 3)
    out = scenes.prepare_scene(book)
    assert len(key_of(book, out)["cards"]) == 2


def test_an_ungraded_pair_scene_counts_as_the_last_pair_scene(book):
    grade_all_cards(book)
    graded(book, 4, "c01-01", None, record_type="ungraded")
    graded(book, 4, "c01-02", None, record_type="ungraded")
    graded(book, 5, "c02-01", 3)
    out = scenes.prepare_scene(book)
    assert len(key_of(book, out)["cards"]) == 1


def test_a_focused_prepare_stays_single(book):
    grade_all_cards(book)
    storage.write_json_atomic(storage.focus_path(book, A), {
        "schema_version": 1, "focus": FOCUS_TEXT, "card_ids": ["c01-01", "c01-02"]})
    out = scenes.prepare_scene(book, focused=True)
    assert len(key_of(book, out)["cards"]) == 1


def test_a_card_related_through_a_duplicate_is_mapped_to_the_primary_of_its_group(data_dir):
    groups = [group("c01-01", related=["c02-01"], centrality=5, relevance=5),
              group("c01-02", duplicates=["c02-01"], centrality=4, relevance=4)]
    make_ranked_book(data_dir, A, groups)
    graded(data_dir, 1, "c01-01", 3)
    graded(data_dir, 2, "c01-02", 2)
    graded(data_dir, 3, "c01-02", 2)
    out = scenes.prepare_scene(data_dir)
    # c01-01 was practised longest ago, so it is the main card. Its related card c02-01 is a duplicate inside the
    # group of c01-02, so the second card is that group's primary card c01-02.
    assert [card["id"] for card in key_of(data_dir, out)["cards"]] == ["c01-01", "c01-02"]


def test_the_second_card_is_chosen_from_the_grades_of_the_main_cards_book(data_dir):
    make_ranked_book(data_dir, A, related_groups(c01_01_related=("c01-02", "c02-01")))
    make_ranked_book(data_dir, B, groups_with_scores((1, 1), (1, 1), (1, 1)))
    # Book other has a card with the same id as demo's c02-01 and low scores (mean 1.0, latest 3, not weak).
    # If the grades of the two books were mixed, demo's c02-01 would look weaker than c01-02.
    for number, (slug, card, score) in enumerate([
            (A, "c01-01", 3), (B, "c02-01", 0), (B, "c02-01", 0), (B, "c02-01", 3), (A, "c01-02", 2),
            (A, "c02-01", 3), (B, "c01-01", 3), (B, "c01-02", 3)], start=1):
        graded(data_dir, number, card, score, slug=slug)
    out = scenes.prepare_scene(data_dir)
    assert out["book"] == A and [card["id"] for card in key_of(data_dir, out)["cards"]] == ["c01-01", "c01-02"]
    assert not storage.scene_key_path(data_dir, B, out["scene_id"]).exists()


def test_scenes_of_another_book_count_toward_the_gap(data_dir):
    # demo's pool is c01-01 and c01-02 (c02-01 is a duplicate of c01-02); other's pool is one card.
    make_ranked_book(data_dir, A, [group("c01-01", related=["c01-02"], centrality=5, relevance=5),
                                   group("c01-02", duplicates=["c02-01"], centrality=4, relevance=4)])
    make_ranked_book(data_dir, B, [group("c01-01", ["c01-02", "c02-01"], centrality=1, relevance=1)])
    graded(data_dir, 1, "c01-01", 3)
    graded(data_dir, 2, "c01-02", 3)
    graded(data_dir, 3, "c01-01", 3, slug=B)
    out = scenes.prepare_scene(data_dir)
    # Two graded scenes in demo and one in other: three in all, so the scene pairs.
    assert out["book"] == A and len(key_of(data_dir, out)["cards"]) == 2


def test_with_only_the_scenes_of_one_book_the_gap_is_not_reached(data_dir):
    make_ranked_book(data_dir, A, [group("c01-01", related=["c01-02"], centrality=5, relevance=5),
                                   group("c01-02", duplicates=["c02-01"], centrality=4, relevance=4)])
    graded(data_dir, 1, "c01-01", 3)
    graded(data_dir, 2, "c01-02", 3)
    out = scenes.prepare_scene(data_dir)
    assert len(key_of(data_dir, out)["cards"]) == 1


# --- waiting scenes ---------------------------------------------------------------------------------------------

def test_a_waiting_pair_scene_is_reused_with_both_cards(book):
    grade_all_cards(book)
    first = scenes.prepare_scene(book)
    again = scenes.prepare_scene(book)
    assert again["scene_id"] == first["scene_id"]
    assert len(key_of(book, again)["cards"]) == 2


def test_a_waiting_pair_scene_whose_second_card_left_the_ranking_is_abandoned(book):
    grade_all_cards(book)
    first = scenes.prepare_scene(book)
    path = storage.scene_key_path(book, A, first["scene_id"])
    key = json.loads(path.read_text())
    key["cards"][1] = {**key["cards"][1], "id": "c99-99"}
    storage.write_json_atomic(path, key)
    again = scenes.prepare_scene(book)
    assert again["scene_id"] != first["scene_id"]
    assert scene_state.load_state(book, A, first["scene_id"])["status"] == config.SCENE_ABANDONED


def test_a_waiting_pair_scene_is_abandoned_by_a_focused_call(book):
    grade_all_cards(book)
    first = scenes.prepare_scene(book)
    storage.write_json_atomic(storage.focus_path(book, A), {
        "schema_version": 1, "focus": FOCUS_TEXT, "card_ids": ["c01-01", "c01-02"]})
    again = scenes.prepare_scene(book, focused=True)
    assert again["scene_id"] != first["scene_id"]
    assert len(key_of(book, again)["cards"]) == 1
    assert scene_state.load_state(book, A, first["scene_id"])["status"] == config.SCENE_ABANDONED


def test_the_previous_scenes_in_a_pair_key_are_those_of_the_main_card(book):
    grade_all_cards(book)
    out = scenes.prepare_scene(book)
    assert key_of(book, out)["previous_scenes"] == []


# --- the brief check of a pair scene ---------------------------------------------------------------------------

def brief_for(book, **overrides):
    from tests.book_factory import good_brief, write_brief
    out = scenes.prepare_scene(book)
    write_brief(book, A, out["scene_id"], good_brief(out["scene_id"], **overrides))
    return out["scene_id"]


def test_a_brief_that_names_the_second_technique_is_rejected_without_naming_it_back(book):
    from scenework import brief_check
    grade_all_cards(book, (3, 2, 3))              # the second card is c01-02, "Labeling emotions"
    scene = brief_for(book, scene="You start by labeling emotions.")
    result = brief_check.check_brief(book, scene)
    assert result["status"] == "retry" and result["problems"] == ["scene names the technique or copies the card's quote"]
    assert "abeling" not in json.dumps(result)


def test_a_brief_that_copies_the_second_quote_is_rejected(book):
    from scenework import brief_check
    from tests.book_factory import card_quote
    grade_all_cards(book, (3, 2, 3))
    scene = brief_for(book, holds_if=card_quote("c01-02"))
    assert brief_check.check_brief(book, scene)["status"] == "retry"


def test_a_clean_brief_passes_for_a_pair_scene(book):
    from scenework import brief_check
    grade_all_cards(book, (3, 2, 3))
    assert brief_check.check_brief(book, brief_for(book)) == {"status": "ok"}


def test_a_problem_message_that_would_echo_the_second_technique_is_withheld(book):
    from scenework import brief_check
    from tests.book_factory import good_brief, write_brief
    grade_all_cards(book, (3, 2, 3))
    out = scenes.prepare_scene(book)
    bad = good_brief(out["scene_id"])
    bad["Labeling emotions"] = "an extra key named after the second technique"
    write_brief(book, A, out["scene_id"], bad)
    assert brief_check.check_brief(book, out["scene_id"])["problems"] == [config.BRIEF_WITHHELD_PROBLEM]
