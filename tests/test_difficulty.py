import pytest

from scenework import config, difficulty, history

SLUG = "demo"


def test_the_levels_are_ordered_from_easy_to_hard_and_start_at_easy():
    assert config.DIFFICULTY_LEVELS == ("easy", "firm", "hard")
    assert config.DIFFICULTY_START == "easy"


# --- one step: every level against every score ---------------------------------------------------------------

@pytest.mark.parametrize("level,score,expected", [
    ("easy", 3, "firm"), ("firm", 3, "hard"),                  # a top score moves one level up
    ("easy", 2, "easy"), ("firm", 2, "firm"), ("hard", 2, "hard"),     # a middle score keeps the level
    ("hard", 1, "firm"), ("firm", 1, "easy"),                  # a low score moves one level down
    ("hard", 0, "firm"), ("firm", 0, "easy"),
])
def test_one_score_moves_the_level_one_step_or_none(level, score, expected):
    assert difficulty.next_level(level, score) == expected


@pytest.mark.parametrize("score", [0, 1])
def test_the_level_never_goes_below_easy(score):
    assert difficulty.next_level("easy", score) == "easy"


def test_the_level_never_goes_past_hard():
    assert difficulty.next_level("hard", 3) == "hard"


def test_an_unknown_level_is_rejected():
    with pytest.raises(ValueError, match="Unknown difficulty level"):
        difficulty.next_level("brutal", 3)


# --- a list of scores ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("scores,expected", [
    ([], "easy"),
    ([2], "easy"),
    ([3], "firm"),
    ([3, 3], "hard"),
    ([3, 3, 3, 3], "hard"),
    ([3, 3, 1], "firm"),
    ([3, 3, 2], "hard"),
    ([3, 1, 1, 1], "easy"),
    ([0, 0, 3], "firm"),               # the bottom bound holds, so the first scores do not build a debt
    ([3, 3, 3, 0], "firm"),            # the top bound holds, so one low score takes one step down only
    ([2, 2, 2], "easy"),
])
def test_the_scores_are_replayed_oldest_first(scores, expected):
    assert difficulty.level_for_scores(scores) == expected


# --- from the effective grades of a book ---------------------------------------------------------------------

def grade(data_dir, number, card_id, score):
    history.append_record(data_dir, SLUG, "grade", {"scene_id": f"s20260101-00000{number}-aaaa",
                                                    "card_id": card_id, "setting": "work", "score": score})


def level(data_dir, card_id="c01-01"):
    return difficulty.card_level(history.effective_grades(data_dir, SLUG), card_id)


def test_a_card_without_grades_starts_at_easy(data_dir):
    assert level(data_dir) == "easy"


def test_only_the_scores_of_the_card_count(data_dir):
    grade(data_dir, 1, "c01-01", 3)
    grade(data_dir, 2, "c01-02", 3)
    grade(data_dir, 3, "c01-02", 3)
    assert level(data_dir, "c01-01") == "firm" and level(data_dir, "c01-02") == "hard"


def test_an_overrule_changes_the_level(data_dir):
    grade(data_dir, 1, "c01-01", 3)
    grade(data_dir, 2, "c01-01", 3)
    assert level(data_dir) == "hard"
    history.append_record(data_dir, SLUG, "overrule", {"scene_id": "s20260101-000002-aaaa", "card_id": "c01-01", "score": 1})
    assert level(data_dir) == "easy"          # the scores are now 3 then 1


def test_an_overrule_upwards_changes_the_level(data_dir):
    grade(data_dir, 1, "c01-01", 2)
    assert level(data_dir) == "easy"
    history.append_record(data_dir, SLUG, "overrule", {"scene_id": "s20260101-000001-aaaa", "card_id": "c01-01", "score": 3})
    assert level(data_dir) == "firm"


def test_an_undo_changes_the_level(data_dir):
    grade(data_dir, 1, "c01-01", 3)
    grade(data_dir, 2, "c01-01", 3)
    history.append_record(data_dir, SLUG, "undo", {"scene_id": "s20260101-000002-aaaa"})
    assert level(data_dir) == "firm"


def test_an_ungraded_scene_does_not_move_the_level(data_dir):
    grade(data_dir, 1, "c01-01", 3)
    history.append_record(data_dir, SLUG, "ungraded", {"scene_id": "s20260101-000002-aaaa", "card_id": "c01-01",
                                                       "setting": "work"})
    assert level(data_dir) == "firm"


# --- a scene with two cards ----------------------------------------------------------------------------------

@pytest.mark.parametrize("levels,expected", [
    (["hard", "easy"], "easy"), (["easy", "hard"], "easy"), (["firm", "hard"], "firm"),
    (["hard", "firm"], "firm"), (["hard", "hard"], "hard"), (["firm", "firm"], "firm"), (["easy"], "easy"),
    (["hard"], "hard"),
])
def test_a_scene_has_the_easiest_level_of_its_cards(levels, expected):
    assert difficulty.easiest_level(levels) == expected


def test_no_levels_or_an_unknown_level_is_an_error():
    with pytest.raises(ValueError, match="no levels"):
        difficulty.easiest_level([])
    with pytest.raises(ValueError, match="Unknown difficulty level"):
        difficulty.easiest_level(["easy", "brutal"])
