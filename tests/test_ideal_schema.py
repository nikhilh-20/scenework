import pytest

from scenework import config, ideal_schema

SCENE = "s20260101-000001-aaaa"
CARD = "c01-01"
OPENING = "I need a straight answer: when will it ship?"


REAL = ["It sounds like you are under pressure.", "What would a safe date look like?", "Let me check that."]


def user(text="Sorry, I lost you. Is it the timing?", note="Keeps them on the point.", replaces=None):
    return {"speaker": "user", "text": text, "note": note, "replaces": replaces}


def partner(text="It is the timing, mostly."):
    return {"speaker": "partner", "text": text}


def good(**overrides):
    ideal = {"scene_id": SCENE, "card_ids": [CARD], "lines": [partner(OPENING), user(), partner()],
             "takeaway": "Ask what is behind the date."}
    ideal.update(overrides)
    return ideal


def problems(ideal, real=REAL, card_ids=(CARD,)):
    return ideal_schema.ideal_problems(ideal, SCENE, list(card_ids), OPENING, real)


def test_a_good_ideal_has_no_problems():
    assert problems(good()) == []


def test_a_user_note_may_be_null():
    assert problems(good(lines=[partner(OPENING), user(note=None)])) == []


def test_the_conversation_may_end_on_a_user_line():
    assert problems(good(lines=[partner(OPENING), user(), partner(), user("What is the real deadline?")])) == []


# --- top-level fields ---------------------------------------------------------------------------

def test_missing_and_extra_keys_are_problems():
    ideal = good()
    del ideal["takeaway"]
    ideal["extra"] = 1
    assert problems(ideal) == ["ideal: missing key(s) takeaway", "ideal: unexpected key(s) extra"]


@pytest.mark.parametrize("value", ["s20260101-000001-bbbb", 5, None])
def test_a_wrong_scene_id_is_a_problem(value):
    assert problems(good(scene_id=value)) == [f"scene_id must be {SCENE}"]


@pytest.mark.parametrize("value", [["c09-09"], [], None, "c01-01", CARD, [CARD, CARD], [5]])
def test_wrong_card_ids_are_a_problem(value):
    assert problems(good(card_ids=value)) == [f"card_ids must be {[CARD]}"]


def test_the_old_single_card_id_field_is_rejected():
    ideal = good()
    del ideal["card_ids"]
    ideal["card_id"] = CARD
    assert problems(ideal) == ["ideal: missing key(s) card_ids", "ideal: unexpected key(s) card_id"]


def test_two_card_ids_must_match_the_key_in_order():
    assert problems(good(card_ids=[CARD, "c01-02"]), card_ids=(CARD, "c01-02")) == []
    assert problems(good(card_ids=["c01-02", CARD]), card_ids=(CARD, "c01-02")) == [
        f"card_ids must be {[CARD, 'c01-02']}"]
    assert problems(good(card_ids=[CARD]), card_ids=(CARD, "c01-02")) == [f"card_ids must be {[CARD, 'c01-02']}"]


@pytest.mark.parametrize("takeaway", ["", "   ", None, 5, ["x"]])
def test_the_takeaway_must_be_text(takeaway):
    assert len(problems(good(takeaway=takeaway))) == 1


# --- the list of lines --------------------------------------------------------------------------

@pytest.mark.parametrize("lines", [[], None, "text", {"a": 1}, 5])
def test_lines_must_be_a_non_empty_list(lines):
    assert problems(good(lines=lines)) == ["lines must be a list with at least one line"]


def test_a_line_that_is_not_an_object_is_a_problem():
    result = problems(good(lines=[partner(OPENING), "hello", partner()]))
    assert "line 2 must be an object" in result


@pytest.mark.parametrize("speaker", ["narrator", None, 5, "User", ""])
def test_an_unknown_speaker_is_a_problem(speaker):
    result = problems(good(lines=[partner(OPENING), user(), {"speaker": speaker, "text": "x"}]))
    assert result == [f"line 3 has an unknown speaker: {speaker!r}"]


def test_a_partner_line_may_not_have_a_note():
    result = problems(good(lines=[{**partner(OPENING), "note": None}, user(), partner()]))
    assert result == ["line 1: unexpected key(s) note"]


def test_a_user_line_needs_a_note_key():
    no_note = {"speaker": "user", "text": "What is the real deadline?", "replaces": None}
    assert problems(good(lines=[partner(OPENING), no_note])) == ["line 2: missing key(s) note"]


def test_a_user_line_needs_a_replaces_key():
    no_replaces = {"speaker": "user", "text": "What is the real deadline?", "note": None}
    assert problems(good(lines=[partner(OPENING), no_replaces])) == ["line 2: missing key(s) replaces"]


def test_a_partner_line_may_not_have_replaces():
    result = problems(good(lines=[{**partner(OPENING), "replaces": None}, user(), partner()]))
    assert result == ["line 1: unexpected key(s) replaces"]


def test_a_line_with_an_extra_key_is_a_problem():
    assert problems(good(lines=[partner(OPENING), {**user(), "mood": "calm"}])) == ["line 2: unexpected key(s) mood"]


@pytest.mark.parametrize("text", ["", "  ", None, 5])
def test_a_line_text_must_be_text(text):
    result = problems(good(lines=[partner(OPENING), user(text=text), partner()]))
    assert len(result) == 1 and result[0].startswith("line 2 text")


def test_a_line_text_over_the_limit_is_a_problem():
    long_text = "x" * (config.MAX_IDEAL_LINE_CHARS + 1)
    assert problems(good(lines=[partner(OPENING), user(text=long_text)])) == [
        f"line 2 text is longer than {config.MAX_IDEAL_LINE_CHARS} characters"]


def test_a_line_text_at_the_limit_is_fine():
    assert problems(good(lines=[partner(OPENING), user(text="x" * config.MAX_IDEAL_LINE_CHARS)])) == []


@pytest.mark.parametrize("note", ["", "  ", 5, ["x"]])
def test_a_note_must_be_null_or_text(note):
    result = problems(good(lines=[partner(OPENING), user(note=note)]))
    assert len(result) == 1 and result[0].startswith("line 2 note")


# --- order and opening --------------------------------------------------------------------------

def test_the_first_line_must_be_the_partner_opening_line_word_for_word():
    result = problems(good(lines=[partner("I need an answer: when will it ship?"), user()]))
    assert result == ["line 1 must be the other person's opening line of the real conversation, word for word"]


def test_the_opening_line_is_compared_exactly():
    assert problems(good(lines=[partner(OPENING + " "), user()])) != []


def test_a_conversation_that_starts_with_the_user_is_a_problem():
    result = problems(good(lines=[user(), partner(OPENING)]))
    assert ("line 1 must be spoken by the partner, because the speakers take turns (the partner first)"
            in result)
    assert "line 2 must be spoken by the user, because the speakers take turns (the partner first)" in result


def test_two_user_lines_in_a_row_are_a_problem():
    result = problems(good(lines=[partner(OPENING), user(), user("Another one.")]))
    assert result == ["line 3 must be spoken by the partner, because the speakers take turns (the partner first)"]


def test_two_partner_lines_in_a_row_are_a_problem():
    result = problems(good(lines=[partner(OPENING), partner("Well?"), user(), partner()]))
    assert result == ["line 2 must be spoken by the user, because the speakers take turns (the partner first)",
                      "line 3 must be spoken by the partner, because the speakers take turns (the partner first)",
                      "line 4 must be spoken by the user, because the speakers take turns (the partner first)"]


# --- user line count ----------------------------------------------------------------------------

def test_a_conversation_with_no_user_line_is_a_problem():
    assert problems(good(lines=[partner(OPENING)])) == ["the conversation needs at least one user line"]


def pairs(count):
    lines = [partner(OPENING)]
    for number in range(count):
        lines += [user(f"User line {number} here."), partner(f"Partner line {number}.")]
    return lines


def test_the_most_allowed_number_of_user_lines_is_allowed():
    assert config.MAX_IDEAL_USER_LINES == 10
    assert problems(good(lines=pairs(config.MAX_IDEAL_USER_LINES))) == []


def test_one_user_line_more_than_the_most_allowed_is_a_problem():
    assert problems(good(lines=pairs(11))) == [
        f"the conversation has 11 user lines; the most allowed is {config.MAX_IDEAL_USER_LINES}"]


# --- end markers --------------------------------------------------------------------------------

@pytest.mark.parametrize("marker", ["[SCENE OVER: deal]", "[SCENE OVER: walk-away]", "  [SCENE OVER: deal]  "])
def test_a_line_that_is_an_end_marker_is_a_problem(marker):
    result = problems(good(lines=[partner(OPENING), user(), partner(marker)]))
    assert result == ["line 3 contains a scene end marker, which is not allowed"]


def test_an_end_marker_on_its_own_line_inside_a_longer_text_is_a_problem():
    result = problems(good(lines=[partner(OPENING), user(), partner("Fine, deal.\n[SCENE OVER: deal]")]))
    assert result == ["line 3 contains a scene end marker, which is not allowed"]


def test_an_end_marker_in_a_user_line_is_a_problem():
    result = problems(good(lines=[partner(OPENING), user("[SCENE OVER: deal]")]))
    assert result == ["line 2 contains a scene end marker, which is not allowed"]


def test_text_that_only_mentions_an_end_marker_is_fine():
    assert problems(good(lines=[partner(OPENING), user("I will not write [SCENE OVER: deal] here ok.")])) == []


def test_every_problem_is_returned_together():
    ideal = good(takeaway="", lines=[user("[SCENE OVER: deal]"), {"speaker": "x", "text": "y"}])
    assert len(problems(ideal)) >= 4


# --- "replaces": the real user line a user line is the better version of ----------------------------

def with_replaces(*values):
    """A conversation with one user line per value; each value is that line's "replaces"."""
    lines = [partner(OPENING)]
    for number, value in enumerate(values, start=1):
        lines += [user(f"Ideal user line {number}.", replaces=value), partner(f"Partner line {number}.")]
    return good(lines=lines)


def test_replaces_may_be_null_on_every_user_line():
    assert problems(with_replaces(None, None)) == []


def test_replaces_may_be_an_exact_copy_of_a_real_line():
    assert problems(with_replaces(REAL[0])) == []


def test_replaces_may_follow_the_real_order_with_null_in_between():
    assert problems(with_replaces(REAL[0], None, REAL[1], REAL[2])) == []


def test_a_real_line_may_be_skipped():
    assert problems(with_replaces(REAL[0], REAL[2])) == []
    assert problems(with_replaces(REAL[1])) == []


def test_every_real_line_may_be_replaced_in_order():
    assert problems(with_replaces(*REAL)) == []


@pytest.mark.parametrize("value", [5, True, False, ["x"], {"a": 1}, 1.5])
def test_replaces_of_the_wrong_type_is_a_problem(value):
    result = problems(with_replaces(value))
    assert result == ["line 2 replaces must be a string"]


@pytest.mark.parametrize("value", ["", "   ", "\n"])
def test_an_empty_replaces_is_a_problem(value):
    assert problems(with_replaces(value)) == ["line 2 replaces is empty"]


@pytest.mark.parametrize("near_miss", [REAL[0].upper(), REAL[0].lower(),
                                       REAL[0].replace("you", "you  "), REAL[0][:-1]])
def test_a_near_miss_of_a_real_line_is_not_a_real_line(near_miss):
    assert problems(with_replaces(near_miss)) == [
        'line 2 "replaces" is not one of the user\'s real lines, word for word']


def test_a_text_that_is_nowhere_in_the_transcript_is_not_a_real_line():
    assert problems(with_replaces("Something the user never said.")) == [
        'line 2 "replaces" is not one of the user\'s real lines, word for word']


def test_the_same_real_line_used_twice_is_a_problem():
    result = problems(with_replaces(REAL[0], REAL[0]))
    assert len(result) == 1 and result[0].startswith('line 4 "replaces" is a real line of the user, but it comes before')
    assert "the one line 2 replaces" in result[0]


def test_going_back_in_the_real_order_is_a_problem():
    result = problems(with_replaces(REAL[1], REAL[0]))
    assert len(result) == 1 and result[0].startswith('line 4 "replaces" is a real line of the user, but it comes before')


def test_a_problem_names_the_line_that_was_replaced_last():
    result = problems(with_replaces(REAL[0], None, REAL[2], REAL[1]))
    assert len(result) == 1 and result[0].startswith('line 8 "replaces"') and "the one line 6 replaces" in result[0]


def test_a_line_not_in_the_transcript_is_reported_and_the_next_one_still_matches():
    result = problems(with_replaces(REAL[1], "never said", REAL[2]))
    assert result == ['line 4 "replaces" is not one of the user\'s real lines, word for word']


def test_a_rejected_out_of_order_line_does_not_move_the_pointer():
    # Line 2 matches the last real line. Line 4 goes back to the first (a problem). If that
    # rejected line moved the pointer, line 6 (the second real line) would wrongly pass.
    result = problems(with_replaces(REAL[2], REAL[0], REAL[1]))
    assert [problem[:16] for problem in result] == ['line 4 "replaces', 'line 6 "replaces']


def test_spaces_and_line_breaks_at_the_ends_are_not_compared():
    real = ["  Okay, fine.\n"]
    assert problems(with_replaces("Okay, fine."), real=real) == []


def test_spaces_inside_the_line_are_compared():
    assert problems(with_replaces("Okay,  fine."), real=["Okay, fine."]) == [
        'line 2 "replaces" is not one of the user\'s real lines, word for word']


def test_two_identical_real_lines_can_each_be_used_once_in_order():
    twice = ["Okay.", "Okay.", "Fine."]
    assert problems(with_replaces("Okay.", "Okay.", "Fine."), real=twice) == []


def test_two_identical_real_lines_cannot_be_used_three_times():
    twice = ["Okay.", "Okay.", "Fine."]
    result = problems(with_replaces("Okay.", "Okay.", "Okay."), real=twice)
    assert len(result) == 1 and result[0].startswith('line 6 "replaces" is a real line of the user')


def test_an_identical_line_after_a_later_one_is_out_of_order():
    result = problems(with_replaces("Fine.", "Okay."), real=["Okay.", "Okay.", "Fine."])
    assert len(result) == 1 and result[0].startswith('line 4 "replaces" is a real line of the user')


def test_more_replaces_than_real_lines_is_a_problem():
    result = problems(with_replaces(REAL[0], REAL[1], REAL[2], REAL[2]))
    assert len(result) == 1 and result[0].startswith('line 8 "replaces" is a real line of the user')


def test_a_replaces_when_the_user_said_nothing_is_not_a_real_line():
    assert problems(with_replaces(REAL[0]), real=[]) == [
        'line 2 "replaces" is not one of the user\'s real lines, word for word']


def test_null_replaces_is_fine_when_the_user_said_nothing():
    assert problems(with_replaces(None), real=[]) == []


def test_every_bad_replaces_is_reported_together():
    assert len(problems(with_replaces("a", "b", REAL[0], REAL[0]))) == 3


def test_a_replaces_of_the_wrong_type_is_not_also_checked_against_the_transcript():
    assert problems(with_replaces(5, REAL[0])) == ["line 2 replaces must be a string"]
