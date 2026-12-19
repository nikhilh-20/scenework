import pytest

from bookpractice import ranking_schema
from bookpractice.errors import SchemaError
from tests.book_factory import PROFILE, PROFILE_QUOTE_LIFE, PROFILE_QUOTE_WORK, group

IDS = {"c01-01", "c01-02", "c02-01"}
VALUES = list(PROFILE.values())


def validate(groups, ids=IDS):
    return ranking_schema.validate_ranking({"groups": groups}, ids, VALUES)


def problems_of(obj, ids=IDS):
    with pytest.raises(SchemaError) as error:
        ranking_schema.validate_ranking(obj, ids, VALUES)
    return error.value.problems


def good_groups():
    return [group("c01-01", ["c02-01"]), group("c01-02")]


def test_a_good_reply_returns_its_groups():
    groups = good_groups()
    assert validate(groups) == groups


# --- top level -------------------------------------------------------------------------------

def test_missing_and_extra_top_level_keys():
    assert problems_of({}) == ["output: missing key(s) groups"]
    assert "output: unexpected key(s) extra" in problems_of({"groups": good_groups(), "extra": 1})


@pytest.mark.parametrize("value", [[], "x", None, {"a": 1}])
def test_groups_must_be_a_non_empty_list(value):
    assert problems_of({"groups": value}) == ["groups must be a non-empty list"]


# --- one group -------------------------------------------------------------------------------

def test_group_that_is_not_an_object():
    assert "group 1 must be an object" in problems_of({"groups": ["c01-01"]})


def test_missing_and_extra_group_keys():
    bad = group("c01-01")
    del bad["reason"]
    bad["note"] = "x"
    problems = problems_of({"groups": [bad, group("c01-02", ["c02-01"])]})
    assert problems == ["group 1: missing key(s) reason", "group 1: unexpected key(s) note"]


def test_primary_must_be_a_string():
    problems = problems_of({"groups": [group(5, ["c01-02", "c02-01"])]})
    assert "group 1 primary must be a string" in problems


@pytest.mark.parametrize("key", ["duplicates", "related"])
def test_id_lists_must_be_lists_of_strings(key):
    wrong_type = {**group("c01-01"), key: "c01-02"}
    assert f"group 1 {key} must be a list" in problems_of({"groups": [wrong_type]})
    wrong_item = {**group("c01-01"), key: [3]}
    assert f"group 1 {key} holds a value that is not a string: 3" in problems_of({"groups": [wrong_item]})


@pytest.mark.parametrize("key", ["centrality", "relevance"])
@pytest.mark.parametrize("value, text", [(-1, "from 0 to 5, got -1"), (6, "from 0 to 5, got 6"),
                                         (True, "must be an integer, got True"),
                                         (False, "must be an integer, got False"),
                                         (3.0, "must be an integer, got 3.0"),
                                         ("3", "must be an integer, got '3'"),
                                         (None, "must be an integer, got None")])
def test_scores_must_be_integers_from_zero_to_five(key, value, text):
    problems = problems_of({"groups": [group("c01-01", ["c01-02", "c02-01"], **{key: value})]})
    assert any(p.startswith(f"group 1 {key}") and text in p for p in problems)


@pytest.mark.parametrize("value", [0, 5])
def test_score_limits_are_allowed(value):
    validate([group("c01-01", ["c01-02", "c02-01"], centrality=value, relevance=value,
                    quote="" if value == 0 else PROFILE_QUOTE_WORK)])


@pytest.mark.parametrize("value", ["", "   ", 4, None])
def test_reason_must_be_non_empty_text(value):
    problems = problems_of({"groups": [group("c01-01", ["c01-02", "c02-01"], reason=value)]})
    assert [p for p in problems if p.startswith("group 1 reason")]


# --- profile quote -------------------------------------------------------------------------------

def test_empty_quote_is_allowed_for_relevance_zero_only():
    others = ["c01-02", "c02-01"]
    validate([group("c01-01", others, relevance=0, quote="")])
    problems = problems_of({"groups": [group("c01-01", others, relevance=1, quote="")]})
    assert problems == ["group 1 profile_quote is empty; it may be empty only when relevance is 0"]


def test_empty_quote_is_not_allowed_when_relevance_is_false():
    problems = problems_of({"groups": [group("c01-01", ["c01-02", "c02-01"], relevance=False, quote="")]})
    assert any("profile_quote is empty" in p for p in problems)


@pytest.mark.parametrize("blank", ["   ", "\n\t "])
def test_a_whitespace_only_quote_counts_as_empty(blank):
    others = ["c01-02", "c02-01"]
    validate([group("c01-01", others, relevance=0, quote=blank)])
    problems = problems_of({"groups": [group("c01-01", others, relevance=1, quote=blank)]})
    assert problems == ["group 1 profile_quote is empty; it may be empty only when relevance is 0"]


def test_a_found_quote_is_allowed_for_relevance_zero_too():
    validate([group("c01-01", ["c01-02", "c02-01"], relevance=0, quote=PROFILE_QUOTE_LIFE)])


def test_quote_may_come_from_any_of_the_three_answers():
    for quote in (PROFILE_QUOTE_WORK, PROFILE_QUOTE_LIFE, "stay calm when someone pushes back"):
        validate([group("c01-01", ["c01-02", "c02-01"], quote=quote)])


def test_quote_must_be_found_in_the_profile():
    problems = problems_of({"groups": [group("c01-01", ["c01-02", "c02-01"], quote="I never said this at all")]})
    assert problems == ["group 1 profile_quote is not found in the profile: I never said this at all"]


def test_quote_that_matches_after_normalizing_quotes_and_spacing():
    values = ["I\u2019m always   on call for my team and it is tiring."]
    ranking_schema.validate_ranking(
        {"groups": [group("c01-01", ["c01-02", "c02-01"], quote="I'm always on call for my team")]},
        IDS, values)


@pytest.mark.parametrize("quote, text", [("negotiate deadlines", "has 2 words"),
                                         (" ".join(["word"] * 41), "has 41 words")])
def test_quote_word_count_limits(quote, text):
    problems = problems_of({"groups": [group("c01-01", ["c01-02", "c02-01"], quote=quote)]})
    assert any(text in p for p in problems)


def test_quote_with_an_ellipsis_is_rejected():
    problems = problems_of({"groups": [group("c01-01", ["c01-02", "c02-01"],
                                             quote="I manage a small support team ... deadlines")]})
    assert any("ellipsis" in p for p in problems)


def test_quote_that_is_not_a_string():
    problems = problems_of({"groups": [group("c01-01", ["c01-02", "c02-01"], quote=7)]})
    assert "group 1 profile_quote must be a string" in problems


# --- card ids ---------------------------------------------------------------------------------------

def test_unknown_id_in_primary_duplicates_and_related():
    problems = problems_of({"groups": [group("zz-01", ["zz-02", "c01-01", "c01-02", "c02-01"], ["zz-03"])]})
    assert problems == ["group 1 primary names an unknown card id: zz-01",
                        "group 1 duplicates names an unknown card id: zz-02",
                        "group 1 related names an unknown card id: zz-03"]


def test_a_card_id_that_is_missing():
    problems = problems_of({"groups": [group("c01-01", ["c01-02"])]})
    assert problems == ["card ids missing from every group: c02-01"]


def test_several_missing_ids_are_listed_in_order():
    problems = problems_of({"groups": [group("c02-01")]})
    assert problems == ["card ids missing from every group: c01-01, c01-02"]


def test_an_id_twice_as_primary_in_two_groups():
    problems = problems_of({"groups": [group("c01-01", ["c02-01"]), group("c01-01", ["c01-02"])]})
    assert problems == ["card id c01-01 appears 2 times as a primary or duplicate; it must appear once"]


def test_an_id_as_primary_and_as_a_duplicate_elsewhere():
    problems = problems_of({"groups": [group("c01-01", ["c02-01"]), group("c01-02", ["c01-01"])]})
    assert problems == ["card id c01-01 appears 2 times as a primary or duplicate; it must appear once"]


def test_an_id_repeated_in_one_duplicates_list():
    problems = problems_of({"groups": [group("c01-01", ["c02-01", "c02-01", "c01-02"])]})
    assert problems == ["card id c02-01 appears 2 times as a primary or duplicate; it must appear once"]


def test_related_holding_its_own_primary_or_duplicate():
    problems = problems_of({"groups": [group("c01-01", ["c02-01"], ["c01-01", "c02-01"]), group("c01-02")]})
    assert problems == ["group 1 related holds a card of its own group: c01-01",
                        "group 1 related holds a card of its own group: c02-01"]


def test_related_may_name_a_card_of_another_group():
    validate([group("c01-01", ["c02-01"], ["c01-02"]), group("c01-02", related=["c01-01"])])


def test_id_problems_are_still_found_when_another_group_is_malformed():
    problems = problems_of({"groups": ["junk", group("c01-01")]})
    assert "group 1 must be an object" in problems
    assert "card ids missing from every group: c01-02, c02-01" in problems


def test_all_problems_are_reported_together():
    bad = group("c01-01", centrality=9, relevance=True, quote="")
    problems = problems_of({"groups": [bad], "extra": 1})
    assert len(problems) >= 4
