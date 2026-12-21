import pytest

from scenework import config, focus_schema
from scenework.errors import SchemaError

IDS = {"c01-01", "c01-02", "c02-01"}
FOCUS = "someone pushes back hard and I fold"


def validate(obj, ids=IDS):
    return focus_schema.validate_focus(obj, ids)


def problems_of(obj, ids=IDS):
    with pytest.raises(SchemaError) as error:
        focus_schema.validate_focus(obj, ids)
    return error.value.problems


def test_a_good_reply_returns_the_focus_and_the_ids():
    assert validate({"focus": FOCUS, "card_ids": ["c02-01", "c01-01"]}) == (FOCUS, ["c02-01", "c01-01"])


def test_an_empty_id_list_is_valid_and_means_no_card_fits():
    assert validate({"focus": FOCUS, "card_ids": []}) == (FOCUS, [])


def test_the_most_ids_allowed_are_accepted():
    ids = {f"c01-{n:02d}" for n in range(config.FOCUS_MAX_CARDS + 1)}
    chosen = sorted(ids)[:config.FOCUS_MAX_CARDS]
    assert validate({"focus": FOCUS, "card_ids": chosen}, ids) == (FOCUS, chosen)


def test_one_id_more_than_the_limit_is_rejected():
    ids = {f"c01-{n:02d}" for n in range(config.FOCUS_MAX_CARDS + 1)}
    problems = problems_of({"focus": FOCUS, "card_ids": sorted(ids)}, ids)
    assert problems == [f"card_ids has {config.FOCUS_MAX_CARDS + 1} ids; it may have at most {config.FOCUS_MAX_CARDS}"]


def test_the_focus_text_may_have_the_most_characters_allowed():
    text = "x" * config.FOCUS_MAX_CHARS
    assert validate({"focus": text, "card_ids": []})[0] == text


def test_a_focus_text_over_the_limit_is_rejected():
    problems = problems_of({"focus": "x" * (config.FOCUS_MAX_CHARS + 1), "card_ids": []})
    assert problems == [f"focus is longer than {config.FOCUS_MAX_CHARS} characters"]


@pytest.mark.parametrize("value, problem", [("", "focus is empty"), ("   ", "focus is empty"),
                                            (5, "focus must be a string"), (None, "focus must be a string"),
                                            (["a"], "focus must be a string")])
def test_a_focus_that_is_not_a_non_empty_string_is_rejected(value, problem):
    assert problems_of({"focus": value, "card_ids": []}) == [problem]


def test_missing_and_extra_keys_are_rejected():
    assert problems_of({}) == ["output: missing key(s) card_ids, focus"]
    assert problems_of({"focus": FOCUS}) == ["output: missing key(s) card_ids"]
    assert problems_of({"card_ids": []}) == ["output: missing key(s) focus"]
    assert problems_of({"focus": FOCUS, "card_ids": [], "techniques": ["x"]}) == [
        "output: unexpected key(s) techniques"]


@pytest.mark.parametrize("value", ["c01-01", None, {"a": 1}, 5])
def test_card_ids_must_be_a_list(value):
    assert problems_of({"focus": FOCUS, "card_ids": value}) == ["card_ids must be a list"]


def test_an_id_that_is_not_a_string_is_rejected():
    problems = problems_of({"focus": FOCUS, "card_ids": ["c01-01", 5, None]})
    assert problems == ["card_ids holds a value that is not a string: 5",
                        "card_ids holds a value that is not a string: None"]


def test_an_unknown_id_is_rejected():
    assert problems_of({"focus": FOCUS, "card_ids": ["c09-09", "c01-01"]}) == [
        "card_ids names an unknown card id: c09-09"]


def test_a_repeated_id_is_rejected_once():
    assert problems_of({"focus": FOCUS, "card_ids": ["c01-01", "c01-02", "c01-01", "c01-01"]}) == [
        "card_ids lists c01-01 more than once"]


def test_every_problem_is_collected():
    problems = problems_of({"focus": "", "card_ids": ["c09-09", "c01-01", "c01-01"], "x": 1})
    assert len(problems) == 4
