import json
import re

import pytest

from scenework import config, history, ideal, scene_state, scenes, storage
from scenework.errors import BookError
from tests.book_factory import make_ranked_book, write_raw
from tests.scene_factory import (IDEAL_USER_TEXTS, OPENING_LINE, REAL_USER_LINES, SLUG, graded_scene, ideal_reply,
                                 judge_reply, start_playing_scene, write_ideal_grade, write_ideal_reply)


@pytest.fixture
def scene(data_dir):
    """A finished scene with an accepted grade, in a ranked book."""
    make_ranked_book(data_dir, SLUG)
    return graded_scene(data_dir)


def checks(data_dir, name):
    path = storage.checks_log_path(data_dir, SLUG)
    return [r for r in map(json.loads, path.read_text().splitlines()) if r["check"] == name]


def checked(data_dir, scene_id, attempt=1, **overrides):
    """Write the writer's reply and run check_ideal, which must pass."""
    write_ideal_reply(data_dir, scene_id, attempt, **overrides)
    assert ideal.check_ideal(data_dir, scene_id, attempt)["status"] == "ok"


def judged(data_dir, scene_id, attempt=1, **overrides):
    """Write the judge's reply and run accept_ideal."""
    write_ideal_grade(data_dir, scene_id, attempt, **overrides)
    return ideal.accept_ideal(data_dir, scene_id, attempt)


# --- check_ideal: a good reply --------------------------------------------------------------------------

def test_a_good_reply_writes_the_transcript_for_the_judge(data_dir, scene):
    write_ideal_reply(data_dir, scene)
    result = ideal.check_ideal(data_dir, scene, 1)
    path = storage.raw_ideal_transcript_path(data_dir, SLUG, scene, 1)
    assert result == {"status": "ok", "judge_transcript": str(path.resolve())}
    records = [json.loads(line) for line in path.read_text().splitlines()]
    assert all(set(record) == config.TRANSCRIPT_KEYS for record in records)
    assert [(r["speaker"], r["turn"]) for r in records] == [
        ("partner", 0), ("user", 1), ("partner", 1), ("user", 2), ("partner", 2)]
    assert [r["text"] for r in records if r["speaker"] == "user"] == IDEAL_USER_TEXTS
    assert records[0]["text"] == OPENING_LINE


def test_replaces_never_reaches_the_judge(data_dir, scene):
    write_ideal_reply(data_dir, scene)
    ideal.check_ideal(data_dir, scene, 1)
    text = storage.raw_ideal_transcript_path(data_dir, SLUG, scene, 1).read_text()
    assert "replaces" not in text
    for real_line in REAL_USER_LINES:
        assert real_line not in text


def test_the_judge_transcript_has_no_notes_and_no_mention_of_an_ideal(data_dir, scene):
    write_ideal_reply(data_dir, scene)
    ideal.check_ideal(data_dir, scene, 1)
    text = storage.raw_ideal_transcript_path(data_dir, SLUG, scene, 1).read_text()
    assert "keeps them on the point" not in text.lower() and "ideal" not in text.lower()


def test_a_conversation_that_ends_on_a_user_line_is_written_with_that_turn(data_dir, scene):
    reply = ideal_reply(data_dir, scene)
    reply["lines"] = reply["lines"][:-1]
    write_raw(storage.raw_ideal_path(data_dir, SLUG, scene, 1), reply)
    assert ideal.check_ideal(data_dir, scene, 1)["status"] == "ok"
    last = json.loads(storage.raw_ideal_transcript_path(data_dir, SLUG, scene, 1).read_text().splitlines()[-1])
    assert (last["speaker"], last["turn"]) == ("user", 2)


def test_a_good_reply_is_logged(data_dir, scene):
    checked(data_dir, scene)
    [record] = checks(data_dir, "ideal_check")
    assert (record["scene_id"], record["attempt"], record["status"], record["problems"]) == (scene, 1, "ok", [])


def test_the_real_score_and_the_history_are_not_touched(data_dir, scene):
    before = history.read_records(data_dir, SLUG)
    checked(data_dir, scene)
    assert history.read_records(data_dir, SLUG) == before


# --- check_ideal: refusals --------------------------------------------------------------------------------

def test_check_is_refused_while_a_scene_is_in_play(data_dir, scene):
    start_playing_scene(data_dir, SLUG)
    with pytest.raises(BookError, match="Not available during a practice scene"):
        ideal.check_ideal(data_dir, scene, 1)


@pytest.mark.parametrize("attempt", [0, 4, -1])
def test_check_needs_an_attempt_from_one_to_three(data_dir, scene, attempt):
    with pytest.raises(BookError, match="attempt number must be from 1 to 3"):
        ideal.check_ideal(data_dir, scene, attempt)


def test_check_of_an_unknown_scene_is_refused(data_dir, scene):
    with pytest.raises(BookError, match="No scene found"):
        ideal.check_ideal(data_dir, "s20200101-000000-ffff", 1)


def test_check_of_a_scene_without_an_accepted_grade_is_refused(data_dir):
    make_ranked_book(data_dir, SLUG)
    scene_id = start_playing_scene(data_dir, SLUG)
    scenes.end_scene(data_dir, scene_state.read_active(data_dir), "deal")
    scenes.finish_scene(data_dir, scene_id)
    with pytest.raises(BookError, match="has no accepted grade"):
        ideal.check_ideal(data_dir, scene_id, 1)


def test_check_of_a_scene_graded_as_ungraded_is_refused(data_dir):
    from scenework import grading
    make_ranked_book(data_dir, SLUG)
    scene_id = start_playing_scene(data_dir, SLUG)
    scenes.end_scene(data_dir, scene_state.read_active(data_dir), "deal")
    scenes.finish_scene(data_dir, scene_id)
    assert [grading.grade_scene(data_dir, scene_id, n)["status"] for n in (1, 2, 3)] == ["retry", "retry", "failed"]
    with pytest.raises(BookError, match="has no accepted grade"):
        ideal.check_ideal(data_dir, scene_id, 1)


def test_check_of_a_scene_that_has_an_ideal_conversation_is_refused(data_dir, scene):
    checked(data_dir, scene)
    assert judged(data_dir, scene)["status"] == "ok"
    with pytest.raises(BookError, match="already has an ideal conversation"):
        ideal.check_ideal(data_dir, scene, 2)


def test_a_second_check_of_the_same_attempt_is_refused_and_keeps_the_transcript(data_dir, scene):
    checked(data_dir, scene)
    path = storage.raw_ideal_transcript_path(data_dir, SLUG, scene, 1)
    before = path.read_text()
    with pytest.raises(BookError, match="already checked"):
        ideal.check_ideal(data_dir, scene, 1)
    assert path.read_text() == before


# --- check_ideal: bad replies -----------------------------------------------------------------------------

def test_a_missing_reply_file_is_a_problem_not_a_crash(data_dir, scene):
    result = ideal.check_ideal(data_dir, scene, 1)
    assert result["status"] == "retry" and "File not found" in result["problems"][0]


def test_a_reply_that_is_not_clean_json_is_rejected(data_dir, scene):
    write_raw(storage.raw_ideal_path(data_dir, SLUG, scene, 1), "Here you go:\n{}")
    assert ideal.check_ideal(data_dir, scene, 1)["status"] == "retry"


def test_a_reply_with_a_bad_line_is_rejected_with_the_problem_and_no_transcript(data_dir, scene):
    write_ideal_reply(data_dir, scene, takeaway="")
    result = ideal.check_ideal(data_dir, scene, 1)
    assert result == {"status": "retry", "problems": ["takeaway is empty"]}
    assert not storage.raw_ideal_transcript_path(data_dir, SLUG, scene, 1).exists()


def test_a_reply_that_changes_the_opening_line_is_rejected(data_dir, scene):
    reply = ideal_reply(data_dir, scene)
    reply["lines"][0]["text"] = "Hello, any news on the release?"
    write_raw(storage.raw_ideal_path(data_dir, SLUG, scene, 1), reply)
    [problem] = ideal.check_ideal(data_dir, scene, 1)["problems"]
    assert "opening line" in problem


def test_a_replaces_that_is_not_a_real_line_is_rejected_and_logged(data_dir, scene):
    write_ideal_reply(data_dir, scene, replaces=[REAL_USER_LINES[0] + " extra", None])
    result = ideal.check_ideal(data_dir, scene, 1)
    assert result == {"status": "retry", "problems": [
        'line 2 "replaces" is not one of the user\'s real lines, word for word']}
    assert not storage.raw_ideal_transcript_path(data_dir, SLUG, scene, 1).exists()
    assert checks(data_dir, "ideal_check")[0]["problems"] == result["problems"]


def test_the_partner_opening_line_is_not_a_user_line_to_replace(data_dir, scene):
    write_ideal_reply(data_dir, scene, replaces=[OPENING_LINE, None])
    assert ideal.check_ideal(data_dir, scene, 1)["problems"] == [
        'line 2 "replaces" is not one of the user\'s real lines, word for word']


def test_a_replaces_out_of_order_is_rejected(data_dir, scene):
    write_ideal_reply(data_dir, scene, replaces=[REAL_USER_LINES[1], REAL_USER_LINES[0]])
    [problem] = ideal.check_ideal(data_dir, scene, 1)["problems"]
    assert problem.startswith('line 4 "replaces" is a real line of the user, but it comes before')


def test_a_real_line_replaced_twice_is_rejected(data_dir, scene):
    write_ideal_reply(data_dir, scene, replaces=[REAL_USER_LINES[0], REAL_USER_LINES[0]])
    [problem] = ideal.check_ideal(data_dir, scene, 1)["problems"]
    assert problem.startswith('line 4 "replaces" is a real line of the user')


def test_a_reply_without_the_replaces_key_is_rejected(data_dir, scene):
    reply = ideal_reply(data_dir, scene)
    del reply["lines"][1]["replaces"]
    write_raw(storage.raw_ideal_path(data_dir, SLUG, scene, 1), reply)
    assert ideal.check_ideal(data_dir, scene, 1)["problems"] == ["line 2: missing key(s) replaces"]


def test_the_real_transcript_is_the_one_replaces_is_checked_against(data_dir):
    make_ranked_book(data_dir, SLUG)
    scene_id = graded_scene(data_dir, user_lines=["One.", "Two."])
    write_ideal_reply(data_dir, scene_id, replaces=["One.", "Two."])
    assert ideal.check_ideal(data_dir, scene_id, 1)["status"] == "ok"


def test_a_reply_for_another_scene_or_card_is_rejected(data_dir, scene):
    reply = ideal_reply(data_dir, scene)
    reply.update(scene_id="s20200101-000000-ffff", card_ids=["c99-99"])
    write_raw(storage.raw_ideal_path(data_dir, SLUG, scene, 1), reply)
    problems = ideal.check_ideal(data_dir, scene, 1)["problems"]
    assert problems[0].startswith("scene_id must be ") and problems[1].startswith("card_ids must be ")


def test_retry_twice_then_failed(data_dir, scene):
    statuses = []
    for attempt in (1, 2, 3):
        write_ideal_reply(data_dir, scene, attempt, takeaway="")
        statuses.append(ideal.check_ideal(data_dir, scene, attempt)["status"])
    assert statuses == ["retry", "retry", "failed"]
    assert [r["status"] for r in checks(data_dir, "ideal_check")] == ["retry", "retry", "failed"]
    assert checks(data_dir, "ideal_check")[2]["problems"] == ["takeaway is empty"]


def test_a_later_attempt_can_pass_after_a_rejected_one(data_dir, scene):
    write_ideal_reply(data_dir, scene, 1, takeaway="")
    assert ideal.check_ideal(data_dir, scene, 1)["status"] == "retry"
    write_ideal_reply(data_dir, scene, 2)
    assert ideal.check_ideal(data_dir, scene, 2)["status"] == "ok"


# --- accept_ideal: a good conversation ----------------------------------------------------------------------

def test_a_good_judge_reply_accepts_and_shows_the_conversation(data_dir, scene):
    checked(data_dir, scene)
    result = judged(data_dir, scene)
    key = json.loads(storage.scene_key_path(data_dir, SLUG, scene).read_text())
    assert result == {
        "status": "ok", "techniques": [key["cards"][0]["technique"]],
        "counterpart_role": "Dana, a sales lead who wants the support team to move faster.",
        "lines": [
            {"speaker": "partner", "text": OPENING_LINE},
            {"speaker": "user", "text": IDEAL_USER_TEXTS[0], "note": None, "your_line": REAL_USER_LINES[0]},
            {"speaker": "partner", "text": "Better partner answer 1."},
            {"speaker": "user", "text": IDEAL_USER_TEXTS[1], "note": "It keeps them on the point.",
             "your_line": REAL_USER_LINES[1]},
            {"speaker": "partner", "text": "Better partner answer 2."}],
        "takeaway": "Ask what is behind the date."}


def test_the_accepted_ideal_is_saved(data_dir, scene):
    checked(data_dir, scene)
    judged(data_dir, scene)
    saved = json.loads(storage.scene_ideal_path(data_dir, SLUG, scene).read_text())
    assert set(saved) == {"scene_id", "card_ids", "attempt", "lines", "takeaway", "judge_summaries", "accepted_at"}
    assert saved["scene_id"] == scene and saved["attempt"] == 1 and saved["judge_summaries"] == ["Used it well."]
    assert saved["card_ids"] == ["c01-01"]
    assert saved["lines"] == ideal_reply(data_dir, scene)["lines"] and saved["takeaway"] == "Ask what is behind the date."
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00", saved["accepted_at"])


def test_the_history_and_the_real_grade_are_not_changed(data_dir, scene):
    grade_file = storage.scene_grade_path(data_dir, SLUG, scene)
    before = (history.read_records(data_dir, SLUG), grade_file.read_text())
    checked(data_dir, scene)
    judged(data_dir, scene)
    assert (history.read_records(data_dir, SLUG), grade_file.read_text()) == before
    assert [g["score"] for g in history.effective_grades(data_dir, SLUG)] == [2]


def test_acceptance_and_the_judge_quote_checks_are_logged(data_dir, scene):
    checked(data_dir, scene)
    judged(data_dir, scene)
    [record] = checks(data_dir, "ideal_accept")
    assert (record["scene_id"], record["attempt"], record["status"], record["problems"]) == (scene, 1, "ok", [])
    ideal_quotes = [r for r in checks(data_dir, "grade_quote") if r.get("ideal")]
    assert [(r["user_line"], r["passed"], r["attempt"]) for r in ideal_quotes] == [(IDEAL_USER_TEXTS[0], True, 1)]
    real_quotes = [r for r in checks(data_dir, "grade_quote") if not r.get("ideal")]
    assert len(real_quotes) == 1


def test_a_later_attempt_is_accepted_after_a_rejected_judge_reply(data_dir, scene):
    checked(data_dir, scene, 1)
    assert judged(data_dir, scene, 1, score=2)["status"] == "retry"
    checked(data_dir, scene, 2)
    result = judged(data_dir, scene, 2)
    assert result["status"] == "ok"
    assert json.loads(storage.scene_ideal_path(data_dir, SLUG, scene).read_text())["attempt"] == 2


# --- accept_ideal: your_line is the line each ideal line replaces ---------------------------------------------------

def your_lines(result):
    return [line["your_line"] for line in result["lines"] if line["speaker"] == "user"]


def test_your_line_is_what_the_line_replaces(data_dir, scene):
    checked(data_dir, scene)
    assert your_lines(judged(data_dir, scene)) == REAL_USER_LINES


def test_a_line_that_replaces_nothing_shows_null(data_dir):
    make_ranked_book(data_dir, SLUG)
    scene_id = graded_scene(data_dir, user_lines=["It sounds like you are under pressure."])
    checked(data_dir, scene_id, replaces=["It sounds like you are under pressure.", None])
    assert your_lines(judged(data_dir, scene_id)) == ["It sounds like you are under pressure.", None]


def test_an_extra_ideal_exchange_does_not_shift_the_later_pairs(data_dir):
    """The ideal adds an exchange at the start; by position the later lines would show the wrong "You said"."""
    make_ranked_book(data_dir, SLUG)
    real = ["Real one.", "Real two."]
    scene_id = graded_scene(data_dir, user_lines=real)
    texts = ["Extra check-in line.", "Better one.", "Better two."]
    checked(data_dir, scene_id, user_texts=texts, replaces=[None, "Real one.", "Real two."])
    assert your_lines(judged(data_dir, scene_id, user_line=texts[1])) == [None, "Real one.", "Real two."]


def test_a_dropped_real_line_does_not_shift_the_later_pairs(data_dir):
    make_ranked_book(data_dir, SLUG)
    scene_id = graded_scene(data_dir, user_lines=["Real one.", "Real two.", "Real three."])
    checked(data_dir, scene_id, replaces=["Real one.", "Real three."])
    assert your_lines(judged(data_dir, scene_id)) == ["Real one.", "Real three."]


def test_identical_real_lines_are_each_shown_once_in_order(data_dir):
    make_ranked_book(data_dir, SLUG)
    scene_id = graded_scene(data_dir, user_lines=["Okay.", "Okay."])
    checked(data_dir, scene_id, replaces=["Okay.", "Okay."])
    assert your_lines(judged(data_dir, scene_id)) == ["Okay.", "Okay."]


def test_the_saved_ideal_keeps_replaces_on_the_user_lines(data_dir, scene):
    checked(data_dir, scene)
    judged(data_dir, scene)
    saved = json.loads(storage.scene_ideal_path(data_dir, SLUG, scene).read_text())
    assert [line["replaces"] for line in saved["lines"] if line["speaker"] == "user"] == REAL_USER_LINES
    assert all("replaces" not in line for line in saved["lines"] if line["speaker"] == "partner")


def test_partner_lines_have_no_note_and_no_your_line(data_dir, scene):
    checked(data_dir, scene)
    for line in judged(data_dir, scene)["lines"]:
        if line["speaker"] == "partner":
            assert set(line) == {"speaker", "text"}


def test_shown_lines_keeps_the_order_and_copies_replaces():
    lines = [{"speaker": "partner", "text": "p"},
             {"speaker": "user", "text": "u1", "note": "n", "replaces": None},
             {"speaker": "partner", "text": "p2"},
             {"speaker": "user", "text": "u2", "note": None, "replaces": "Real."}]
    assert ideal._shown_lines(lines) == [
        {"speaker": "partner", "text": "p"},
        {"speaker": "user", "text": "u1", "note": "n", "your_line": None},
        {"speaker": "partner", "text": "p2"},
        {"speaker": "user", "text": "u2", "note": None, "your_line": "Real."}]


# --- accept_ideal: refusals ------------------------------------------------------------------------------------

def test_accept_is_refused_while_a_scene_is_in_play(data_dir, scene):
    checked(data_dir, scene)
    start_playing_scene(data_dir, SLUG)
    with pytest.raises(BookError, match="Not available during a practice scene"):
        ideal.accept_ideal(data_dir, scene, 1)


@pytest.mark.parametrize("attempt", [0, 4])
def test_accept_needs_an_attempt_from_one_to_three(data_dir, scene, attempt):
    with pytest.raises(BookError, match="attempt number must be from 1 to 3"):
        ideal.accept_ideal(data_dir, scene, attempt)


def test_accept_of_an_unknown_scene_is_refused(data_dir, scene):
    with pytest.raises(BookError, match="No scene found"):
        ideal.accept_ideal(data_dir, "s20200101-000000-ffff", 1)


def test_accept_of_a_scene_without_an_accepted_grade_is_refused(data_dir):
    make_ranked_book(data_dir, SLUG)
    scene_id = start_playing_scene(data_dir, SLUG)
    scenes.end_scene(data_dir, scene_state.read_active(data_dir), "deal")
    scenes.finish_scene(data_dir, scene_id)
    with pytest.raises(BookError, match="has no accepted grade"):
        ideal.accept_ideal(data_dir, scene_id, 1)


def test_accept_of_a_scene_that_has_an_ideal_conversation_is_refused_and_keeps_it(data_dir, scene):
    checked(data_dir, scene)
    judged(data_dir, scene)
    path = storage.scene_ideal_path(data_dir, SLUG, scene)
    before = path.read_text()
    with pytest.raises(BookError, match="already has an ideal conversation"):
        ideal.accept_ideal(data_dir, scene, 1)
    assert path.read_text() == before


def test_accept_before_the_check_passed_is_refused(data_dir, scene):
    write_ideal_reply(data_dir, scene)
    write_ideal_grade(data_dir, scene)
    with pytest.raises(BookError, match="has not passed its check"):
        ideal.accept_ideal(data_dir, scene, 1)


def test_accept_of_an_attempt_whose_check_failed_is_refused(data_dir, scene):
    write_ideal_reply(data_dir, scene, takeaway="")
    ideal.check_ideal(data_dir, scene, 1)
    write_ideal_grade(data_dir, scene)
    with pytest.raises(BookError, match="has not passed its check"):
        ideal.accept_ideal(data_dir, scene, 1)


# --- accept_ideal: what the judge found ---------------------------------------------------------------------------

def test_a_score_below_the_top_is_a_retry_that_says_what_the_judge_found(data_dir, scene):
    checked(data_dir, scene)
    result = judged(data_dir, scene, score=2, summary="Only used it once.")
    assert result == {"status": "retry", "problems": ["the judge scored card c01-01 2 of 3: Only used it once."]}
    assert not storage.scene_ideal_path(data_dir, SLUG, scene).exists()


def test_a_partner_that_was_not_fair_is_a_retry_with_the_judge_note(data_dir, scene):
    checked(data_dir, scene)
    result = judged(data_dir, scene, partner_fair=False, partner_notes="Gave in at once.")
    assert result == {"status": "retry",
                      "problems": ["the judge said the other person was not fair: Gave in at once."]}


def test_a_partner_that_left_the_role_is_a_retry_with_the_judge_note(data_dir, scene):
    checked(data_dir, scene)
    result = judged(data_dir, scene, partner_in_character=False, partner_notes="Spoke like a coach.")
    assert result["problems"] == ["the judge said the other person did not stay in character: Spoke like a coach."]


def test_every_finding_of_the_judge_is_returned_together(data_dir, scene):
    checked(data_dir, scene)
    result = judged(data_dir, scene, score=0, partner_fair=False, partner_in_character=False)
    assert len(result["problems"]) == 3


def test_a_judge_reply_that_does_not_pass_the_grade_rules_is_a_retry(data_dir, scene):
    checked(data_dir, scene)
    result = judged(data_dir, scene, score=7)
    assert result["status"] == "retry"
    assert result["problems"][0].startswith("the judge's grade could not be used: grade 1 score must be")


def test_a_judge_quote_that_is_not_in_the_ideal_user_lines_is_rejected_and_logged(data_dir, scene):
    checked(data_dir, scene)
    result = judged(data_dir, scene, user_line=REAL_USER_LINES[0])    # a line the real user said, not the ideal's
    assert result["status"] == "retry" and "not found in any line the user said" in result["problems"][0]
    [quote] = [r for r in checks(data_dir, "grade_quote") if r.get("ideal")]
    assert quote["passed"] is False


def test_a_judge_quote_from_a_partner_line_is_rejected(data_dir, scene):
    checked(data_dir, scene)
    result = judged(data_dir, scene, user_line="Better partner answer 1.")
    assert result["status"] == "retry"


def test_a_missing_judge_reply_is_a_problem_not_a_crash(data_dir, scene):
    checked(data_dir, scene)
    result = ideal.accept_ideal(data_dir, scene, 1)
    assert result["status"] == "retry" and "File not found" in result["problems"][0]


def test_a_judge_reply_that_is_not_clean_json_is_rejected(data_dir, scene):
    checked(data_dir, scene)
    write_raw(storage.raw_ideal_grade_path(data_dir, SLUG, scene, 1), "Grade: 3")
    assert ideal.accept_ideal(data_dir, scene, 1)["status"] == "retry"


def test_a_judge_reply_for_another_card_is_rejected(data_dir, scene):
    checked(data_dir, scene)
    result = judged(data_dir, scene, card_id="c99-99")
    assert result["problems"] == ["the judge's grade could not be used: grade 1 card_id must be c01-01"]


def test_retry_twice_then_failed_on_the_last_attempt(data_dir, scene):
    statuses = []
    for attempt in (1, 2, 3):
        checked(data_dir, scene, attempt)
        statuses.append(judged(data_dir, scene, attempt, score=1)["status"])
    assert statuses == ["retry", "retry", "failed"]
    assert [r["status"] for r in checks(data_dir, "ideal_accept")] == ["retry", "retry", "failed"]
    assert not storage.scene_ideal_path(data_dir, SLUG, scene).exists()
    assert history.effective_grades(data_dir, SLUG)[0]["score"] == 2


# --- the file names of the three agents' replies ------------------------------------------------------------------

def test_each_reply_file_name_is_allowed_for_exactly_one_agent(data_dir, scene):
    names = {"ideal-writer": storage.raw_ideal_path(data_dir, SLUG, scene, 2).name,
             "judge": storage.raw_ideal_grade_path(data_dir, SLUG, scene, 2).name}
    for agent, name in names.items():
        allowed = [other for other, pattern in config.CAPTURE_AGENT_PATTERNS.items() if re.fullmatch(pattern, name)]
        assert allowed == [agent]
    real_grade = storage.raw_grade_path(data_dir, SLUG, scene, 2).name
    assert [a for a, p in config.CAPTURE_AGENT_PATTERNS.items() if re.fullmatch(p, real_grade)] == ["judge"]
    transcript_name = storage.raw_ideal_transcript_path(data_dir, SLUG, scene, 2).name
    assert [a for a, p in config.CAPTURE_AGENT_PATTERNS.items() if re.fullmatch(p, transcript_name)] == []


# --- a scene with two cards -----------------------------------------------------------------------------------

SECOND = "c01-02"


def top_grades(data_dir, scene_id):
    """The judge's grades for the ideal conversation of a scene: the top score for each card."""
    return judge_reply(data_dir, scene_id, score=3, user_line=IDEAL_USER_TEXTS[0])["grades"]


@pytest.fixture
def pair_scene(data_dir):
    """A finished pair scene (cards c01-01 and c01-02) with an accepted grade."""
    make_ranked_book(data_dir, SLUG)
    return graded_scene(data_dir, second_card=SECOND)


def test_the_writer_reply_for_a_pair_scene_names_both_cards_in_order(data_dir, pair_scene):
    assert ideal_reply(data_dir, pair_scene)["card_ids"] == ["c01-01", SECOND]
    write_ideal_reply(data_dir, pair_scene)
    assert ideal.check_ideal(data_dir, pair_scene, 1)["status"] == "ok"


@pytest.mark.parametrize("card_ids", [["c01-01"], [SECOND, "c01-01"], ["c01-01", "c02-01"], ["c01-01", SECOND, "c02-01"]])
def test_a_reply_for_a_pair_scene_with_other_card_ids_is_rejected(data_dir, pair_scene, card_ids):
    write_ideal_reply(data_dir, pair_scene, card_ids=card_ids)
    result = ideal.check_ideal(data_dir, pair_scene, 1)
    assert result["status"] == "retry" and result["problems"] == [f"card_ids must be {['c01-01', SECOND]}"]


def test_a_pair_scene_is_accepted_when_both_cards_score_three(data_dir, pair_scene):
    checked(data_dir, pair_scene)
    result = judged(data_dir, pair_scene)
    assert result["status"] == "ok"
    key = json.loads(storage.scene_key_path(data_dir, SLUG, pair_scene).read_text())
    assert result["techniques"] == [card["technique"] for card in key["cards"]] and len(result["techniques"]) == 2
    saved = json.loads(storage.scene_ideal_path(data_dir, SLUG, pair_scene).read_text())
    assert saved["card_ids"] == ["c01-01", SECOND] and saved["judge_summaries"] == ["Used it well."] * 2


@pytest.mark.parametrize("scores,rejected", [((3, 2), SECOND), ((2, 3), "c01-01"), ((0, 3), "c01-01"), ((3, 0), SECOND)])
def test_a_pair_scene_is_not_accepted_when_one_card_scores_below_three(data_dir, pair_scene, scores, rejected):
    checked(data_dir, pair_scene)
    grades = [dict(item, score=score) for item, score in zip(top_grades(data_dir, pair_scene), scores)]
    result = judged(data_dir, pair_scene, grades=grades)
    assert result["status"] == "retry"
    assert len(result["problems"]) == 1 and f"card {rejected} " in result["problems"][0]
    assert not storage.scene_ideal_path(data_dir, SLUG, pair_scene).exists()


def test_both_cards_below_three_give_one_problem_for_each(data_dir, pair_scene):
    checked(data_dir, pair_scene)
    result = judged(data_dir, pair_scene, score=1)
    assert len(result["problems"]) == 2


def test_a_judge_reply_with_one_grade_for_a_pair_scene_is_rejected(data_dir, pair_scene):
    checked(data_dir, pair_scene)
    result = judged(data_dir, pair_scene, grades=top_grades(data_dir, pair_scene)[:1])
    assert result["status"] == "retry"
    assert result["problems"][0].startswith("the judge's grade could not be used: grades must be a list with exactly one")


def test_the_judge_grades_of_a_pair_scene_must_follow_the_keys_order(data_dir, pair_scene):
    checked(data_dir, pair_scene)
    result = judged(data_dir, pair_scene, grades=top_grades(data_dir, pair_scene)[::-1])
    assert result["status"] == "retry" and len(result["problems"]) == 2


def test_the_quotes_of_both_grades_are_logged_for_the_ideal(data_dir, pair_scene):
    checked(data_dir, pair_scene)
    judged(data_dir, pair_scene)
    ideal_quotes = [r for r in checks(data_dir, "grade_quote") if r.get("ideal")]
    assert len(ideal_quotes) == 2 and all(r["passed"] for r in ideal_quotes)


def test_the_partner_problems_of_a_pair_scene_are_added_to_the_card_problems(data_dir, pair_scene):
    checked(data_dir, pair_scene)
    result = judged(data_dir, pair_scene, score=2, partner_fair=False, partner_in_character=False)
    assert len(result["problems"]) == 4


def test_a_pair_scene_keeps_both_real_grades(data_dir, pair_scene):
    checked(data_dir, pair_scene)
    judged(data_dir, pair_scene)
    assert [(g["card_id"], g["score"]) for g in history.effective_grades(data_dir, SLUG)] == [("c01-01", 2), (SECOND, 2)]
