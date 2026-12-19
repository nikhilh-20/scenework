import pytest

from bookpractice import grade_schema

SCENE, CARD = "s20260101-000001-aaaa", "c01-01"
USER = ["I hear that the date slipped. It sounds like Dana is under pressure from her client.",
        "What would a safe next step look like for you?"]


def good(**overrides):
    grade = {"scene_id": SCENE, "card_id": CARD, "score": 2, "summary": "Used it once.",
             "evidence": [{"user_line": "It sounds like Dana is under pressure", "comment": "A label."}],
             "alternative_technique": None, "partner_in_character": True, "partner_fair": True,
             "partner_notes": "Fair."}
    grade.update(overrides)
    return grade


def problems(grade, user=USER):
    return grade_schema.grade_problems(grade, SCENE, CARD, user)


def test_a_good_grade_has_no_problems():
    assert problems(good()) == []


def test_a_quote_is_matched_after_normalizing_quotes_and_spaces():
    grade = good(evidence=[{"user_line": "It  sounds like\nDana is under pressure", "comment": "x"}])
    assert problems(grade) == []
    assert problems(good(evidence=[{"user_line": "Dana’s team called", "comment": "x"}]), ["Dana's team called me"]) == []


def test_missing_and_extra_keys_are_reported_together():
    grade = good(extra=1)
    del grade["summary"]
    result = problems(grade)
    assert any("missing key(s) summary" in p for p in result) and any("unexpected key(s) extra" in p for p in result)


@pytest.mark.parametrize("field,value", [("scene_id", "s20260101-000002-bbbb"), ("card_id", "c01-02")])
def test_the_ids_must_match(field, value):
    assert problems(good(**{field: value})) == [f"{field} must be {SCENE if field == 'scene_id' else CARD}"]


@pytest.mark.parametrize("score", [-1, 4, 2.0, "2", True, None, [2]])
def test_a_bad_score_is_reported(score):
    assert any("score must be a whole number from 0 to 3" in p for p in problems(good(score=score)))


@pytest.mark.parametrize("field", ["summary", "partner_notes"])
@pytest.mark.parametrize("value", ["", "   ", 5, None])
def test_summary_and_notes_must_be_non_empty_text(field, value):
    assert problems(good(**{field: value})) != []


def test_evidence_must_be_a_list():
    assert problems(good(evidence="x")) == ["evidence must be a list"]
    assert problems(good(evidence={"user_line": "x"})) == ["evidence must be a list"]


@pytest.mark.parametrize("score", [1, 2, 3])
def test_a_score_of_one_or_more_needs_evidence(score):
    assert any("at least one item" in p for p in problems(good(score=score, evidence=[])))


def test_a_score_of_zero_may_have_no_evidence_or_some():
    assert problems(good(score=0, evidence=[])) == []
    assert problems(good(score=0)) == []


def test_an_evidence_item_must_be_an_object_with_two_texts():
    assert problems(good(evidence=["text"])) == ["evidence 1 must be an object"]
    assert any("missing key(s) comment" in p for p in problems(good(evidence=[{"user_line": "It sounds like Dana"}])))
    assert any("comment is empty" in p for p in problems(good(evidence=[{"user_line": "It sounds like Dana",
                                                                          "comment": " "}])))
    assert any("user_line must be a string" in p for p in problems(good(evidence=[{"user_line": 4, "comment": "c"}])))
    assert any("unexpected key(s) extra" in p for p in problems(
        good(evidence=[{"user_line": "It sounds like Dana", "comment": "c", "extra": 1}])))


def test_a_quote_that_is_not_in_the_users_lines_is_reported_and_names_the_quote():
    result = problems(good(evidence=[{"user_line": "You are wrong about everything", "comment": "c"}]))
    assert result == ["evidence 1 user_line is not found in any line the user said: You are wrong about everything"]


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
    assert [p.split(" user_line")[0] for p in result] == ["evidence 2", "evidence 3"]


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


@pytest.mark.parametrize("field", ["scene_id", "card_id"])
@pytest.mark.parametrize("value", [5, None, True, ["c01-01"], {"a": 1}])
def test_an_id_that_is_not_text_is_a_wrong_id(field, value):
    expected = SCENE if field == "scene_id" else CARD
    assert problems(good(**{field: value})) == [f"{field} must be {expected}"]


@pytest.mark.parametrize("quote", ["Dana", "under pressure", " It sounds "])
def test_a_quote_of_fewer_than_three_words_is_rejected(quote):
    assert problems(good(evidence=[{"user_line": quote, "comment": "c"}])) == [
        "evidence 1 user_line has fewer than 3 words and is not a whole line the user said"]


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
