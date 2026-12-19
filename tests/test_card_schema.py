import copy

import pytest

from bookpractice import card_schema, config
from bookpractice.errors import SchemaError
from tests.book_factory import card


def good(cards=None):
    return {"chapter": 2, "cards": [card()] if cards is None else cards}


def problems_of(obj, chapter=2):
    with pytest.raises(SchemaError) as error:
        card_schema.validate_analyst_output(obj, chapter)
    return error.value.problems


def test_valid_output_returns_the_raw_cards():
    assert card_schema.validate_analyst_output(good(), 2) == [card()]


def test_empty_cards_list_is_valid():
    assert card_schema.validate_analyst_output(good([]), 2) == []


def test_fifteen_cards_are_allowed():
    assert len(card_schema.validate_analyst_output(good([card()] * 15), 2)) == 15


def test_sixteen_cards_are_too_many():
    assert any("16 items" in p for p in problems_of(good([card()] * 16)))


@pytest.mark.parametrize("missing", ["chapter", "cards"])
def test_missing_top_level_key(missing):
    obj = good()
    del obj[missing]
    assert any(f"missing key(s) {missing}" in p for p in problems_of(obj))


def test_extra_top_level_key():
    obj = good()
    obj["notes"] = "hi"
    assert any("unexpected key(s) notes" in p for p in problems_of(obj))


@pytest.mark.parametrize("value", [True, False, "2", 2.0, None, [2]])
def test_chapter_must_be_a_real_integer(value):
    obj = good()
    obj["chapter"] = value
    assert any("chapter must be an integer" in p for p in problems_of(obj))


def test_wrong_chapter_number():
    obj = good()
    obj["chapter"] = 3
    assert "chapter must be 2, got 3" in problems_of(obj)


def test_cards_must_be_a_list():
    assert "cards must be a list" in problems_of({"chapter": 2, "cards": {"a": 1}})


def test_card_must_be_an_object():
    assert "card 1 must be an object" in problems_of(good(["text"]))


@pytest.mark.parametrize("field", config.CARD_FIELDS)
def test_missing_card_key(field):
    bad = card()
    del bad[field]
    assert any(f"card 1: missing key(s) {field}" in p for p in problems_of(good([bad])))


def test_extra_card_key():
    assert any("card 1: unexpected key(s) score" in p for p in problems_of(good([card(score=3)])))


@pytest.mark.parametrize("field", config.CARD_FIELDS)
@pytest.mark.parametrize("value", ["", "   \n"])
def test_empty_string_field(field, value):
    assert any(f"card 1 {field} is empty" in p for p in problems_of(good([card(**{field: value})])))


@pytest.mark.parametrize("value", [5, None, ["a"], {"a": 1}, True])
def test_field_must_be_a_string(value):
    assert any("card 1 how must be a string" in p for p in problems_of(good([card(how=value)])))


def test_field_at_the_limit_is_allowed_and_one_over_is_not():
    assert card_schema.validate_analyst_output(good([card(how="x" * config.MAX_CARD_FIELD_CHARS)]), 2)
    over = card(how="x" * (config.MAX_CARD_FIELD_CHARS + 1))
    assert any("card 1 how is longer than 1500" in p for p in problems_of(good([over])))


def test_quote_word_limits():
    five = card(quote="one two three four five")
    six = card(quote="one two three four five six")
    eighty = card(quote=" ".join(["w"] * 80))
    eighty_one = card(quote=" ".join(["w"] * 81))
    assert card_schema.validate_analyst_output(good([six, eighty]), 2)
    assert any("has 5 words" in p for p in problems_of(good([five])))
    assert any("has 81 words" in p for p in problems_of(good([eighty_one])))


@pytest.mark.parametrize("quote", ["one two three ... four five six seven", "one two three … four five six seven"])
def test_ellipsis_in_quote_is_rejected(quote):
    assert any("ellipsis" in p for p in problems_of(good([card(quote=quote)])))


def test_all_problems_are_collected_in_one_error():
    obj = {"chapter": True, "cards": [card(how=""), card(quote="too short"), "text"], "extra": 1}
    problems = problems_of(obj)
    assert len(problems) >= 5
    assert any("unexpected key(s) extra" in p for p in problems)
    assert any("chapter must be an integer" in p for p in problems)
    assert any("card 1 how is empty" in p for p in problems)
    assert any("card 2 quote has 2 words" in p for p in problems)
    assert any("card 3 must be an object" in p for p in problems)


def test_input_is_not_modified():
    obj = good()
    before = copy.deepcopy(obj)
    card_schema.validate_analyst_output(obj, 2)
    assert obj == before
