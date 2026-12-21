import pytest

from scenework import brief_schema
from tests.book_factory import PROFILE, PROFILE_QUOTE_LIFE, PROFILE_QUOTE_WORK, good_brief

SCENE = "s20260101-000001-aaaa"
CARD = {"technique": "Mirroring (echo)", "quote": "Repeat the last three words your counterpart said, then wait."}
VALUES = list(PROFILE.values())


def problems(brief, card=CARD, *more_cards):
    return brief_schema.brief_problems(brief, SCENE, [card, *more_cards], VALUES)


def test_a_good_brief_has_no_problems():
    assert problems(good_brief(SCENE)) == []


def test_the_basis_may_come_from_any_profile_answer():
    assert problems(good_brief(SCENE, profile_basis=PROFILE_QUOTE_LIFE)) == []


def test_missing_and_extra_keys_are_reported():
    brief = good_brief(SCENE)
    del brief["holds_if"]
    brief["extra"] = "x"
    result = problems(brief)
    assert "brief: missing key(s) holds_if" in result and "brief: unexpected key(s) extra" in result


def test_a_brief_written_before_leaves_if_existed_is_rejected():
    brief = good_brief(SCENE)
    del brief["leaves_if"]
    assert "brief: missing key(s) leaves_if" in problems(brief)


@pytest.mark.parametrize("value", ["", "   ", 5, None, ["a"]])
def test_leaves_if_must_be_a_non_empty_string(value):
    assert any(p.startswith("leaves_if") for p in problems(good_brief(SCENE, leaves_if=value)))


def test_leaves_if_may_not_name_the_technique():
    assert problems(good_brief(SCENE, leaves_if="uses mirroring (echo)")) != []


def test_a_brief_without_how_they_argue_is_rejected():
    brief = good_brief(SCENE)
    del brief["how_they_argue"]
    assert "brief: missing key(s) how_they_argue" in problems(brief)


@pytest.mark.parametrize("value", ["", "   ", 5, None, ["a"]])
def test_how_they_argue_must_be_a_non_empty_string(value):
    assert any(p.startswith("how_they_argue") for p in problems(good_brief(SCENE, how_they_argue=value)))


def test_how_they_argue_may_not_name_the_technique():
    assert problems(good_brief(SCENE, how_they_argue="uses mirroring (echo)")) != []


@pytest.mark.parametrize("value", ["", "   ", 5, None, ["a"]])
def test_every_field_must_be_a_non_empty_string(value):
    result = problems(good_brief(SCENE, hidden_concern=value))
    assert any(p.startswith("hidden_concern") for p in result)


def test_a_field_over_the_limit_is_reported():
    result = problems(good_brief(SCENE, scene="x" * 1501))
    assert "scene is longer than 1500 characters" in result
    assert problems(good_brief(SCENE, scene="x" * 1500)) == []


def test_the_scene_id_must_match():
    assert problems(good_brief("s20260101-000002-bbbb")) == [f"scene_id must be {SCENE}"]


@pytest.mark.parametrize("basis,count", [("two words", 2), ("one two three", 3)])
def test_basis_word_count_lower_edge(basis, count):
    result = problems(good_brief(SCENE, profile_basis=basis))
    assert (f"profile_basis has {count} words; it must have 3 to 40" in result) == (count < 3)


def test_basis_over_forty_words_is_rejected():
    result = problems(good_brief(SCENE, profile_basis=" ".join(["word"] * 41)))
    assert any("has 41 words" in p for p in result)


def test_basis_not_in_the_profile_is_rejected():
    assert "profile_basis is not found in the profile" in problems(good_brief(
        SCENE, profile_basis="a passage that the user never wrote down"))


def test_basis_with_curly_quotes_still_matches():
    profile = ["I can't stop the \u201cweekly\u201d meeting from running long."]
    brief = good_brief(SCENE, profile_basis="can't stop the \"weekly\" meeting")
    assert brief_schema.brief_problems(brief, SCENE, [CARD], profile) == []


@pytest.mark.parametrize("text", ["Try MIRRORING her words.", "mirroring (echo) works", "Mirroring (Echo)",
                                  "no   mirroring"])
def test_the_technique_name_in_a_field_is_rejected_in_any_case(text):
    result = problems(good_brief(SCENE, scene=text))
    assert result == ["scene names the technique or copies the card's quote"]


def test_the_name_without_its_parenthesised_part_is_also_rejected():
    assert problems(good_brief(SCENE, holds_if="Mirroring only")) != []


def test_only_the_parenthesised_word_alone_is_not_the_technique_name():
    assert problems(good_brief(SCENE, holds_if="she wants an echo of her words")) == []


def test_a_technique_without_parentheses_is_checked_whole():
    card = {"technique": "Labeling emotions", "quote": CARD["quote"]}
    assert problems(good_brief(SCENE, scene="You are labeling emotions"), card) != []
    assert problems(good_brief(SCENE, scene="You name her emotions"), card) == []


def test_the_quote_copied_into_a_field_is_rejected_even_with_other_quote_characters():
    card = {"technique": "Zzz", "quote": "She said \u201cstay calm\u201d \u2014 and wait for him."}
    result = problems(good_brief(SCENE, scene='Then: She said "stay calm" - and wait for him. Fine.'), card)
    assert result == ["scene names the technique or copies the card's quote"]


def test_part_of_the_quote_is_allowed():
    assert problems(good_brief(SCENE, scene="Repeat the last three words")) == []


def test_the_profile_basis_may_contain_the_technique_name():
    card = {"technique": "negotiate", "quote": CARD["quote"]}
    assert problems(good_brief(SCENE, profile_basis=PROFILE_QUOTE_WORK), card) == []


def test_technique_names_variants():
    assert brief_schema.technique_names("Mirroring (echo)") == {"mirroring (echo)", "mirroring"}
    assert brief_schema.technique_names("Labels") == {"labels"}
    assert brief_schema.technique_names("(only)") == {"(only)"}


# --- a scene with two cards ---------------------------------------------------------------------------

SECOND_CARD = {"technique": "Calibrated questions", "quote": "Ask how, never why, when you need them to solve it."}


def test_a_brief_that_names_the_second_technique_is_rejected():
    result = problems(good_brief(SCENE, scene="You ask calibrated questions"), CARD, SECOND_CARD)
    assert result == ["scene names the technique or copies the card's quote"]


def test_a_brief_that_copies_the_second_quote_is_rejected():
    brief = good_brief(SCENE, holds_if="Ask how, never why, when you need them to solve it.")
    assert problems(brief, CARD, SECOND_CARD) == ["holds_if names the technique or copies the card's quote"]


def test_the_first_card_is_still_checked_in_a_pair_scene():
    assert problems(good_brief(SCENE, scene="uses mirroring (echo)"), CARD, SECOND_CARD) != []


def test_the_second_technique_is_not_checked_when_the_scene_has_one_card():
    assert problems(good_brief(SCENE, scene="You ask calibrated questions"), CARD) == []


def test_a_brief_that_gives_away_neither_card_has_no_problems_in_a_pair_scene():
    assert problems(good_brief(SCENE), CARD, SECOND_CARD) == []
