import pytest

from bookpractice import scheduler

ACTIVE = ["a", "b", "c", "d"]


def grades(*pairs):
    """Grades oldest first from (card_id, score) pairs."""
    return [{"card_id": card_id, "score": score} for card_id, score in pairs]


def scenes(*pairs):
    return [{"card_id": card_id, "setting": setting} for card_id, setting in pairs]


# --- pick_card -----------------------------------------------------------------------------------------

def test_rule_1_ungraded_cards_first_in_rank_order():
    assert scheduler.pick_card(ACTIVE, grades(("a", 0), ("c", 0)), None) == "b"
    assert scheduler.pick_card(ACTIVE, [], None) == "a"


def test_ungraded_card_beats_a_weak_graded_card():
    assert scheduler.pick_card(["a", "b"], grades(("a", 0)), None) == "b"


def test_rule_2_weak_card_with_the_lowest_recent_mean_first():
    history = grades(("a", 1), ("b", 0), ("c", 1), ("d", 3))
    assert scheduler.pick_card(ACTIVE, history, None) == "b"


def test_rule_2_uses_only_the_last_three_scores():
    # a: 3,3,3 then 1,0 -> last three 3,1,0 = 1.33 (latest 0 is weak); b: 1 -> 1.0
    history = grades(("a", 3), ("a", 3), ("a", 3), ("a", 1), ("a", 0), ("b", 1), ("c", 3), ("d", 3))
    assert scheduler.pick_card(ACTIVE, history, None) == "b"


def test_rule_2_all_scores_old_ones_do_not_count_beyond_three():
    # a: 0,0,0,0,1 -> last three 0,0,1 = 0.33; b: 1,1,1 -> 1.0
    history = grades(("a", 0), ("a", 0), ("a", 0), ("a", 0), ("a", 1), ("b", 1), ("b", 1), ("b", 1),
                     ("c", 3), ("d", 3))
    assert scheduler.pick_card(ACTIVE, history, None) == "a"


def test_rule_2_ties_go_to_the_higher_ranked_card():
    history = grades(("c", 1), ("b", 1), ("a", 3), ("d", 3))
    assert scheduler.pick_card(ACTIVE, history, None) == "b"


def test_a_card_is_weak_by_its_latest_score_not_its_mean():
    # a: 0,0,3 has the lowest mean (1.0) but its latest score is 3, so it is not weak.
    # b: 2,1 has mean 1.5 and its latest score is 1, so it is weak and goes first.
    history = grades(("a", 0), ("a", 0), ("a", 3), ("b", 2), ("b", 1), ("c", 3), ("d", 3))
    assert scheduler.pick_card(ACTIVE, history, None) == "b"


def test_a_score_of_exactly_the_weak_limit_is_not_weak():
    history = grades(("a", 2), ("b", 3), ("c", 3), ("d", 3))
    assert scheduler.pick_card(ACTIVE, history, None) == "a"     # not weak: oldest latest practice


def test_rule_3_oldest_latest_practice_first():
    history = grades(("a", 3), ("b", 3), ("c", 3), ("d", 3), ("a", 3))
    assert scheduler.pick_card(ACTIVE, history, None) == "b"


def test_rule_3_ties_in_rank_order_when_positions_match():
    # Positions are unique per grade, so the tie-break is only a stable fallback; check order is stable.
    assert scheduler.pick_card(["b", "a"], grades(("b", 3), ("a", 3)), None) == "b"


def test_the_last_card_is_skipped_for_the_next_candidate():
    assert scheduler.pick_card(ACTIVE, [], "a") == "b"


def test_the_last_card_is_skipped_across_rules():
    # a is the only ungraded card and was the last one: the next candidate is the weak card c.
    history = grades(("b", 3), ("c", 0), ("d", 3))
    assert scheduler.pick_card(["a", "b", "c", "d"], history, "a") == "c"


def test_a_single_active_card_is_returned_even_if_it_was_the_last():
    assert scheduler.pick_card(["a"], [], "a") == "a"


def test_grades_of_cards_that_are_not_active_are_ignored():
    assert scheduler.pick_card(["a", "b"], grades(("z", 0), ("a", 3)), None) == "b"


def test_no_active_cards_is_an_error():
    with pytest.raises(ValueError):
        scheduler.pick_card([], [], None)


# --- pick_setting --------------------------------------------------------------------------------------

def test_no_scenes_gives_the_first_setting():
    assert scheduler.pick_setting("a", []) == "work"


def test_the_setting_practised_least_for_this_card_wins():
    practised = scenes(("a", "work"), ("a", "work"), ("a", "daily_life"))
    assert scheduler.pick_setting("a", practised) == "daily_life"
    practised = scenes(("a", "daily_life"), ("a", "daily_life"), ("a", "work"))
    assert scheduler.pick_setting("a", practised) == "work"


def test_other_cards_do_not_count():
    practised = scenes(("b", "work"), ("b", "work"), ("a", "daily_life"))
    assert scheduler.pick_setting("a", practised) == "work"


def test_a_tie_avoids_the_setting_of_the_most_recent_scene_overall():
    practised = scenes(("a", "work"), ("a", "daily_life"), ("b", "work"))
    assert scheduler.pick_setting("a", practised) == "daily_life"
    practised = scenes(("a", "work"), ("a", "daily_life"), ("b", "daily_life"))
    assert scheduler.pick_setting("a", practised) == "work"


def test_a_new_card_after_a_work_scene_gets_daily_life():
    assert scheduler.pick_setting("b", scenes(("a", "work"))) == "daily_life"


def test_a_new_card_after_a_daily_life_scene_gets_work():
    assert scheduler.pick_setting("b", scenes(("a", "daily_life"))) == "work"
