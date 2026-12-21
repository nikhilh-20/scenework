import pytest

from scenework import grade_schema

SCENE, CARD = "s20260101-000001-aaaa", "c01-01"
USER = ["I hear that the date slipped. It sounds like Dana is under pressure from her client.",
        "What would a safe next step look like for you?"]


def item(card_id=CARD, **overrides):
    """One grade of the reply (for one card)."""
    grade = {"card_id": card_id, "score": 2, "summary": "Used it once.",
             "evidence": [{"user_line": "It sounds like Dana is under pressure", "comment": "A label."}],
             "alternative_technique": None}
    grade.update(overrides)
    return grade


def reply(*items, **overrides):
    """A reply of the judge with the given grades (one grade for CARD when none is given)."""
    grade = {"scene_id": SCENE, "grades": list(items) or [item()], "partner_in_character": True,
             "partner_fair": True, "partner_notes": "Fair."}
    grade.update(overrides)
    return grade


def good(**overrides):
    """A reply for a scene with one card. Overrides that belong to a grade (score, evidence ...) go into
    that grade; the others (scene_id, partner fields ...) go into the reply."""
    item_fields = {key: overrides.pop(key) for key in list(overrides) if key in ITEM_FIELDS}
    return reply(item(**item_fields), **overrides)


ITEM_FIELDS = ("card_id", "score", "summary", "evidence", "alternative_technique")


def problems(grade, user=USER, cards=(CARD,)):
    return grade_schema.grade_problems(grade, SCENE, list(cards), user)


def test_a_good_grade_has_no_problems():
    assert problems(good()) == []


def test_a_quote_is_matched_after_normalizing_quotes_and_spaces():
    grade = good(evidence=[{"user_line": "It  sounds like\nDana is under pressure", "comment": "x"}])
    assert problems(grade) == []
    assert problems(good(evidence=[{"user_line": "Dana’s team called", "comment": "x"}]), ["Dana's team called me"]) == []


def test_missing_and_extra_keys_are_reported_together():
    grade = good(extra=1)
    del grade["grades"][0]["summary"]
    result = problems(grade)
    assert any("grade 1: missing key(s) summary" in p for p in result)
    assert any("unexpected key(s) extra" in p for p in result)


def test_the_old_one_card_format_is_rejected():
    old = {"scene_id": SCENE, "card_id": CARD, "score": 2, "summary": "x", "evidence": [],
           "alternative_technique": None, "partner_in_character": True, "partner_fair": True, "partner_notes": "x"}
    result = problems(old)
    assert any("missing key(s) grades" in p for p in result) and any("unexpected key(s)" in p for p in result)


def test_the_scene_id_must_match():
    assert problems(good(scene_id="s20260101-000002-bbbb")) == [f"scene_id must be {SCENE}"]


def test_the_card_id_must_match():
    assert problems(good(card_id="c01-02")) == [f"grade 1 card_id must be {CARD}"]


@pytest.mark.parametrize("score", [-1, 4, 2.0, "2", True, None, [2]])
def test_a_bad_score_is_reported(score):
    assert any("grade 1 score must be a whole number from 0 to 3" in p for p in problems(good(score=score)))


@pytest.mark.parametrize("field", ["summary", "partner_notes"])
@pytest.mark.parametrize("value", ["", "   ", 5, None])
def test_summary_and_notes_must_be_non_empty_text(field, value):
    assert problems(good(**{field: value})) != []


def test_evidence_must_be_a_list():
    assert problems(good(evidence="x")) == ["grade 1 evidence must be a list"]
    assert problems(good(evidence={"user_line": "x"})) == ["grade 1 evidence must be a list"]


@pytest.mark.parametrize("score", [1, 2, 3])
def test_a_score_of_one_or_more_needs_evidence(score):
    assert any("at least one item" in p for p in problems(good(score=score, evidence=[])))


def test_a_score_of_zero_may_have_no_evidence_or_some():
    assert problems(good(score=0, evidence=[])) == []
    assert problems(good(score=0)) == []


def test_an_evidence_item_must_be_an_object_with_two_texts():
    assert problems(good(evidence=["text"])) == ["grade 1 evidence 1 must be an object"]
    assert any("missing key(s) comment" in p for p in problems(good(evidence=[{"user_line": "It sounds like Dana"}])))
    assert any("comment is empty" in p for p in problems(good(evidence=[{"user_line": "It sounds like Dana",
                                                                          "comment": " "}])))
    assert any("user_line must be a string" in p for p in problems(good(evidence=[{"user_line": 4, "comment": "c"}])))
    assert any("unexpected key(s) extra" in p for p in problems(
        good(evidence=[{"user_line": "It sounds like Dana", "comment": "c", "extra": 1}])))


def test_a_quote_that_is_not_in_the_users_lines_is_reported_and_names_the_quote():
    result = problems(good(evidence=[{"user_line": "You are wrong about everything", "comment": "c"}]))
    assert result == ["grade 1 evidence 1 user_line is not found in any line the user said: You are wrong about everything"]


def test_a_quote_that_is_only_in_a_partner_line_is_rejected():
    # The partner's lines are never passed in, so a passage that only they said cannot be found.
    assert problems(good(evidence=[{"user_line": "When will it ship tomorrow", "comment": "c"}])) != []


def test_a_quote_spread_over_two_user_lines_is_rejected():
    joined = "It sounds like Dana is under pressure from her client. What would a safe next step"
    assert problems(good(evidence=[{"user_line": joined, "comment": "c"}])) != []


@pytest.mark.parametrize("quote", ["It sounds like ... pressure", "It sounds like… pressure"])
def test_a_quote_with_an_ellipsis_is_rejected(quote):
    result = problems(good(evidence=[{"user_line": quote, "comment": "c"}]))
    assert any("ellipsis" in p for p in result) and not any("not found" in p for p in result)


def test_every_bad_evidence_item_is_reported_with_its_number():
    items = [{"user_line": "It sounds like Dana", "comment": "ok"},
             {"user_line": "nothing like this", "comment": "c"},
             {"user_line": "nor this", "comment": "c"}]
    result = problems(good(evidence=items))
    assert [p.split(" user_line")[0] for p in result] == ["grade 1 evidence 2", "grade 1 evidence 3"]


def test_a_long_bad_quote_is_cut_in_the_message():
    result = problems(good(evidence=[{"user_line": "x" * 500, "comment": "c"}]))
    assert len(result[0]) < 200


@pytest.mark.parametrize("value", ["Labeling", None])
def test_alternative_technique_may_be_text_or_null(value):
    assert problems(good(alternative_technique=value)) == []


@pytest.mark.parametrize("value", ["", "  ", 5, True, []])
def test_alternative_technique_must_not_be_empty_or_other_types(value):
    assert problems(good(alternative_technique=value)) != []


@pytest.mark.parametrize("field", ["partner_in_character", "partner_fair"])
@pytest.mark.parametrize("value", ["true", 1, None])
def test_the_partner_flags_must_be_booleans(field, value):
    assert problems(good(**{field: value})) == [f"{field} must be true or false"]


def test_a_transcript_without_user_lines_rejects_any_quote():
    assert problems(good(), []) != []


@pytest.mark.parametrize("value", [5, None, True, ["c01-01"], {"a": 1}])
def test_a_scene_id_that_is_not_text_is_a_wrong_id(value):
    assert problems(good(scene_id=value)) == [f"scene_id must be {SCENE}"]


@pytest.mark.parametrize("value", [5, None, True, ["c01-01"], {"a": 1}])
def test_a_card_id_that_is_not_text_is_a_wrong_id(value):
    assert problems(good(card_id=value)) == [f"grade 1 card_id must be {CARD}"]


@pytest.mark.parametrize("quote", ["Dana", "under pressure", " It sounds "])
def test_a_quote_of_fewer_than_three_words_is_rejected(quote):
    assert problems(good(evidence=[{"user_line": quote, "comment": "c"}])) == [
        "grade 1 evidence 1 user_line has fewer than 3 words and is not a whole line the user said"]


def test_exactly_three_words_is_enough():
    assert problems(good(evidence=[{"user_line": "under pressure from", "comment": "c"}])) == []


@pytest.mark.parametrize("quote", ["sounds like Da", "ounds like Dana is", "It sounds lik", "is under pressur from"])
def test_a_quote_must_start_and_end_at_word_boundaries(quote):
    result = problems(good(evidence=[{"user_line": quote, "comment": "c"}]))
    assert result and "not found in any line the user said" in result[0]


def test_a_quote_may_start_and_end_at_the_edges_of_the_line_and_next_to_punctuation():
    user = ["Hello, Dana. It sounds like a lot!"]
    for quote in ("Hello, Dana. It", "sounds like a lot!", "Dana. It sounds"):
        assert problems(good(evidence=[{"user_line": quote, "comment": "c"}]), user) == []


@pytest.mark.parametrize("quote,user", [("How?", ["How?"]), ("  how?  ", ["how?"]), ("How?", ["Hi", "How?"]),
                                        ("Dana’s", ["Dana's"]), ("Yes", ["Yes"])])
def test_a_short_quote_is_accepted_when_it_is_a_whole_user_line(quote, user):
    assert problems(good(evidence=[{"user_line": quote, "comment": "c"}]), user) == []


@pytest.mark.parametrize("quote,user", [("How?", ["How? Tell me."]), ("How", ["How?"]), ("Tell me", ["How? Tell me"]),
                                        ("under pressure", ["It is under pressure"]), ("How?", [])])
def test_a_short_quote_that_is_only_part_of_a_user_line_is_rejected(quote, user):
    assert problems(good(evidence=[{"user_line": quote, "comment": "c"}]), user) != []


def test_a_short_quote_with_an_ellipsis_is_still_rejected_even_as_a_whole_line():
    assert any("ellipsis" in p for p in problems(good(evidence=[{"user_line": "Well...", "comment": "c"}]), ["Well..."]))


# --- a scene with two cards ----------------------------------------------------------------------------------

CARD_2 = "c01-02"
TWO = (CARD, CARD_2)


def pair(first=None, second=None, **overrides):
    return reply(first or item(CARD), second or item(CARD_2, score=3, summary="Used it well."), **overrides)


def test_a_good_reply_with_two_grades_has_no_problems():
    assert problems(pair(), cards=TWO) == []


def test_the_two_grades_are_checked_on_their_own():
    first = item(CARD, score=7)
    second = item(CARD_2, score=1, evidence=[])
    result = problems(pair(first, second), cards=TWO)
    assert any(p.startswith("grade 1 score must be") for p in result)
    assert any(p.startswith("grade 2 evidence needs at least one item") for p in result)
    assert not any(p.startswith("grade 1 evidence") for p in result)


def test_a_quote_not_said_by_the_user_is_reported_in_the_grade_it_is_in():
    second = item(CARD_2, evidence=[{"user_line": "You never said this at all", "comment": "c"}])
    result = problems(pair(second=second), cards=TWO)
    assert result == ["grade 2 evidence 1 user_line is not found in any line the user said: "
                      "You never said this at all"]


def test_the_grades_must_follow_the_order_of_the_keys_cards():
    result = problems(pair(item(CARD_2), item(CARD)), cards=TWO)
    assert result == [f"grade 1 card_id must be {CARD}", f"grade 2 card_id must be {CARD_2}"]


def test_a_wrong_card_id_in_one_grade_is_reported():
    assert problems(pair(second=item("c02-01")), cards=TWO) == [f"grade 2 card_id must be {CARD_2}"]


def test_the_same_card_twice_is_reported_for_the_second_grade():
    assert problems(pair(second=item(CARD)), cards=TWO) == [f"grade 2 card_id must be {CARD_2}"]


@pytest.mark.parametrize("grades", [[], [item(CARD)], [item(CARD), item(CARD_2), item("c02-01")]])
def test_the_number_of_grades_must_equal_the_number_of_cards(grades):
    result = problems(reply(item()) | {"grades": grades}, cards=TWO)
    assert result and result[0].startswith("grades must be a list with exactly one grade per card")
    assert CARD in result[0] and CARD_2 in result[0]


def test_two_grades_for_a_scene_with_one_card_are_reported():
    result = problems(pair(), cards=(CARD,))
    assert result and result[0].startswith("grades must be a list with exactly one grade per card")


@pytest.mark.parametrize("grades", ["x", None, {"card_id": CARD}, 5])
def test_grades_that_are_not_a_list_are_reported(grades):
    result = problems(reply(item()) | {"grades": grades})
    assert result and result[0].startswith("grades must be a list")


def test_a_grade_that_is_not_an_object_is_reported():
    assert problems(reply("x")) == ["grade 1 must be an object"]


def test_the_partner_fields_are_checked_once_for_the_whole_reply():
    result = problems(pair(partner_fair="yes", partner_notes=""), cards=TWO)
    assert "partner_fair must be true or false" in result and any(p.startswith("partner_notes") for p in result)


def test_a_partner_field_inside_a_grade_is_an_unexpected_key():
    bad = item(CARD, partner_fair=True)
    assert any("unexpected key(s) partner_fair" in p for p in problems(reply(bad)))


def test_the_second_grade_may_name_an_alternative_technique_and_the_first_not():
    second = item(CARD_2, alternative_technique="Asking what is behind the date")
    assert problems(pair(second=second), cards=TWO) == []
    assert any("alternative_technique" in p for p in problems(pair(second=item(CARD_2, alternative_technique="")),
                                                              cards=TWO))
