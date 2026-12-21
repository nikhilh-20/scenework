import json

import pytest

from scenework import history, storage
from scenework.errors import BookError

SLUG = "demo"
S1, S2, S3 = "s20260101-000001-aaaa", "s20260101-000002-bbbb", "s20260101-000003-cccc"


def grade(data_dir, scene_id, card_id="c01-01", setting="work", score=2):
    history.append_record(data_dir, SLUG, "grade", {"scene_id": scene_id, "card_id": card_id,
                                                    "setting": setting, "score": score})


def ungraded(data_dir, scene_id, card_id="c01-01", setting="work"):
    history.append_record(data_dir, SLUG, "ungraded", {"scene_id": scene_id, "card_id": card_id,
                                                       "setting": setting})


def overrule(data_dir, scene_id, score, card_id="c01-01"):
    history.append_record(data_dir, SLUG, "overrule", {"scene_id": scene_id, "card_id": card_id, "score": score})


def undo(data_dir, scene_id):
    history.append_record(data_dir, SLUG, "undo", {"scene_id": scene_id})


def write_line(data_dir, line):
    path = storage.history_path(data_dir, SLUG)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(line + "\n")


# --- reading -------------------------------------------------------------------------------------------

def test_a_book_without_history_has_no_grades(data_dir):
    assert history.effective_grades(data_dir, SLUG) == []
    assert history.practised_scenes(data_dir, SLUG) == []


def test_grades_come_back_in_the_order_written_with_their_time(data_dir):
    grade(data_dir, S1, "c01-01", "work", 3)
    grade(data_dir, S2, "c01-02", "daily_life", 1)
    result = history.effective_grades(data_dir, SLUG)
    assert [(g["scene_id"], g["card_id"], g["setting"], g["score"]) for g in result] == [
        (S1, "c01-01", "work", 3), (S2, "c01-02", "daily_life", 1)]
    assert all("time" in g for g in result)
    assert set(result[0]) == {"scene_id", "card_id", "setting", "score", "time"}


def test_the_latest_overrule_replaces_the_score(data_dir):
    grade(data_dir, S1, score=0)
    overrule(data_dir, S1, 1)
    overrule(data_dir, S1, 3)
    [only] = history.effective_grades(data_dir, SLUG)
    assert only["score"] == 3


def test_an_undone_scene_is_removed_from_grades_and_practice(data_dir):
    grade(data_dir, S1)
    grade(data_dir, S2, "c01-02")
    undo(data_dir, S1)
    assert [g["scene_id"] for g in history.effective_grades(data_dir, SLUG)] == [S2]
    assert [s["scene_id"] for s in history.practised_scenes(data_dir, SLUG)] == [S2]


def test_an_ungraded_scene_has_no_score_but_counts_as_practised(data_dir):
    ungraded(data_dir, S1)
    grade(data_dir, S2, "c01-02")
    assert [g["scene_id"] for g in history.effective_grades(data_dir, SLUG)] == [S2]
    assert [s["scene_id"] for s in history.practised_scenes(data_dir, SLUG)] == [S1, S2]


def test_an_overrule_gives_an_ungraded_scene_a_score(data_dir):
    ungraded(data_dir, S1)
    overrule(data_dir, S1, 2)
    [only] = history.effective_grades(data_dir, SLUG)
    assert only["scene_id"] == S1 and only["score"] == 2


def raw(data_dir, record_type, **fields):
    """Write a record straight into the file, past the checks of append_record."""
    write_line(data_dir, json.dumps({"type": record_type, "time": "t", **fields}))


def test_reading_an_overrule_of_an_unknown_scene_is_an_error(data_dir):
    raw(data_dir, "overrule", scene_id=S1, score=2)
    with pytest.raises(BookError, match="no grade record before it"):
        history.effective_grades(data_dir, SLUG)


def test_reading_an_overrule_after_an_undo_is_an_error(data_dir):
    raw(data_dir, "grade", scene_id=S1, card_id="c01-01", setting="work", score=1)
    raw(data_dir, "undo", scene_id=S1)
    raw(data_dir, "overrule", scene_id=S1, score=3)
    with pytest.raises(BookError, match="no grade record before it"):
        history.effective_grades(data_dir, SLUG)


def test_reading_two_grades_for_one_scene_is_an_error(data_dir):
    for _ in range(2):
        raw(data_dir, "grade", scene_id=S1, card_id="c01-01", setting="work", score=1)
    with pytest.raises(BookError, match="two grade records"):
        history.effective_grades(data_dir, SLUG)


# --- append replays the history -------------------------------------------------------------------------

def lines_in_file(data_dir):
    return storage.history_path(data_dir, SLUG).read_text().splitlines()


def test_append_refuses_an_overrule_or_undo_of_an_unknown_scene_and_writes_nothing(data_dir):
    with pytest.raises(BookError, match="no grade record before it"):
        overrule(data_dir, S1, 2)
    with pytest.raises(BookError, match="no grade record before it"):
        undo(data_dir, S1)
    assert not storage.history_path(data_dir, SLUG).exists()


def test_append_refuses_a_second_grade_for_the_same_card_of_a_scene(data_dir):
    grade(data_dir, S1, "c01-01")
    grade(data_dir, S1, "c01-02")
    with pytest.raises(BookError, match="two grade records for scene .* and card c01-02"):
        grade(data_dir, S1, "c01-02")
    assert len(lines_in_file(data_dir)) == 2


def test_append_refuses_an_overrule_after_an_undo(data_dir):
    grade(data_dir, S1)
    undo(data_dir, S1)
    with pytest.raises(BookError, match="no grade record before it"):
        overrule(data_dir, S1, 3)
    with pytest.raises(BookError, match="no grade record before it"):
        undo(data_dir, S1)
    assert len(lines_in_file(data_dir)) == 2


@pytest.mark.parametrize("second", [grade, ungraded])
def test_append_refuses_a_second_grade_or_ungraded_record_for_one_scene(data_dir, second):
    grade(data_dir, S1)
    with pytest.raises(BookError, match="two grade records"):
        second(data_dir, S1)
    assert len(lines_in_file(data_dir)) == 1


def test_append_accepts_valid_follow_up_records(data_dir):
    ungraded(data_dir, S1)
    overrule(data_dir, S1, 2)
    overrule(data_dir, S1, 3)
    grade(data_dir, S2)
    undo(data_dir, S2)
    assert len(lines_in_file(data_dir)) == 5


def test_append_refuses_to_add_to_a_damaged_history(data_dir):
    write_line(data_dir, "not json")
    with pytest.raises(BookError, match="damaged at line 1"):
        grade(data_dir, S1)
    assert lines_in_file(data_dir) == ["not json"]


def test_an_unknown_record_type_in_the_file_is_an_error(data_dir):
    write_line(data_dir, json.dumps({"type": "praise", "time": "t", "scene_id": S1}))
    with pytest.raises(BookError, match="bad record at line 1"):
        history.read_records(data_dir, SLUG)


def test_a_line_that_is_not_json_is_an_error(data_dir):
    write_line(data_dir, "not json")
    with pytest.raises(BookError, match="damaged at line 1"):
        history.read_records(data_dir, SLUG)


@pytest.mark.parametrize("line", ["[1]", '{"scene_id": "x"}', '{"type": "undo", "scene_id": "%s"}' % S1])
def test_a_line_without_type_or_time_is_an_error(data_dir, line):
    write_line(data_dir, line)
    with pytest.raises(BookError, match="damaged at line 1"):
        history.read_records(data_dir, SLUG)


def test_a_record_with_an_extra_or_missing_field_in_the_file_is_an_error(data_dir):
    write_line(data_dir, json.dumps({"type": "undo", "time": "t", "scene_id": S1, "extra": 1}))
    with pytest.raises(BookError, match="bad record"):
        history.read_records(data_dir, SLUG)


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_blank_line_is_an_error_not_skipped(data_dir, blank):
    grade(data_dir, S1)
    write_line(data_dir, blank)
    with pytest.raises(BookError, match="damaged at line 2"):
        history.read_records(data_dir, SLUG)


# --- writing -------------------------------------------------------------------------------------------

def test_append_adds_type_fields_and_time(data_dir):
    grade(data_dir, S1, score=3)
    [record] = history.read_records(data_dir, SLUG)
    assert record["type"] == "grade" and record["score"] == 3 and "time" in record


def test_append_rejects_an_unknown_type(data_dir):
    with pytest.raises(BookError, match="no record type"):
        history.append_record(data_dir, SLUG, "praise", {"scene_id": S1})
    assert not storage.history_path(data_dir, SLUG).exists()


@pytest.mark.parametrize("fields", [
    {"scene_id": S1},
    {"scene_id": S1, "card_id": "c01-01", "setting": "work", "score": 2, "extra": 1},
])
def test_append_rejects_missing_or_extra_fields(data_dir, fields):
    with pytest.raises(BookError, match="needs exactly these fields"):
        history.append_record(data_dir, SLUG, "grade", fields)


@pytest.mark.parametrize("score", [-1, 4, True, "2", 2.0, None])
def test_append_rejects_a_bad_score(data_dir, score):
    with pytest.raises(BookError, match="score must be a whole number"):
        overrule(data_dir, S1, score)


def test_append_rejects_a_bad_setting_scene_id_or_card_id(data_dir):
    with pytest.raises(BookError, match="setting must be one of"):
        grade(data_dir, S1, setting="holiday")
    with pytest.raises(BookError, match="scene id is not valid"):
        grade(data_dir, "../x")
    with pytest.raises(BookError, match="card id"):
        grade(data_dir, S1, card_id="")


# --- scenes with two cards ----------------------------------------------------------------------------

def grade_pair(data_dir, scene_id, scores=(2, 3), cards=("c01-01", "c01-02"), setting="work"):
    history.append_records(data_dir, SLUG, "grade", [
        {"scene_id": scene_id, "card_id": card, "setting": setting, "score": score}
        for card, score in zip(cards, scores)])


def test_a_pair_scene_has_one_entry_per_card_in_effective_grades_and_practised_scenes(data_dir):
    grade_pair(data_dir, S1, (1, 3))
    grade(data_dir, S2, "c02-01", score=2)
    assert [(g["scene_id"], g["card_id"], g["score"]) for g in history.effective_grades(data_dir, SLUG)] == [
        (S1, "c01-01", 1), (S1, "c01-02", 3), (S2, "c02-01", 2)]
    assert [(s["scene_id"], s["card_id"]) for s in history.practised_scenes(data_dir, SLUG)] == [
        (S1, "c01-01"), (S1, "c01-02"), (S2, "c02-01")]


def test_append_records_writes_nothing_when_one_record_is_refused(data_dir):
    grade(data_dir, S1, "c01-02")
    with pytest.raises(BookError, match="two grade records"):
        grade_pair(data_dir, S1)           # the second record repeats c01-02 of S1
    assert len(lines_in_file(data_dir)) == 1


def test_append_records_refuses_a_bad_record_before_writing_any(data_dir):
    with pytest.raises(BookError, match="score must be a whole number"):
        grade_pair(data_dir, S1, (2, 9))
    assert not storage.history_path(data_dir, SLUG).exists()


def test_an_overrule_with_a_card_id_changes_only_that_card(data_dir):
    grade_pair(data_dir, S1, (1, 3))
    overrule(data_dir, S1, 0, "c01-02")
    assert [(g["card_id"], g["score"]) for g in history.effective_grades(data_dir, SLUG)] == [
        ("c01-01", 1), ("c01-02", 0)]


def test_the_latest_overrule_of_a_card_wins_and_the_other_card_is_kept(data_dir):
    grade_pair(data_dir, S1, (1, 3))
    overrule(data_dir, S1, 2, "c01-01")
    overrule(data_dir, S1, 3, "c01-01")
    assert [(g["card_id"], g["score"]) for g in history.effective_grades(data_dir, SLUG)] == [
        ("c01-01", 3), ("c01-02", 3)]


def test_append_refuses_an_overrule_of_a_card_the_scene_did_not_grade(data_dir):
    grade_pair(data_dir, S1)
    with pytest.raises(BookError, match="no grade record for that card"):
        overrule(data_dir, S1, 2, "c02-01")
    assert len(lines_in_file(data_dir)) == 2


def test_append_refuses_a_new_overrule_without_a_card_id(data_dir):
    grade(data_dir, S1)
    with pytest.raises(BookError, match="needs exactly these fields: card_id, scene_id, score"):
        history.append_record(data_dir, SLUG, "overrule", {"scene_id": S1, "score": 2})
    assert len(lines_in_file(data_dir)) == 1


def test_an_old_overrule_without_a_card_id_applies_to_the_only_card_of_the_scene(data_dir):
    raw(data_dir, "grade", scene_id=S1, card_id="c01-02", setting="work", score=1)
    raw(data_dir, "overrule", scene_id=S1, score=3)
    [only] = history.effective_grades(data_dir, SLUG)
    assert (only["card_id"], only["score"]) == ("c01-02", 3)


def test_an_old_overrule_of_an_ungraded_scene_gives_its_card_a_score(data_dir):
    raw(data_dir, "ungraded", scene_id=S1, card_id="c01-02", setting="work")
    raw(data_dir, "overrule", scene_id=S1, score=2)
    [only] = history.effective_grades(data_dir, SLUG)
    assert (only["card_id"], only["score"]) == ("c01-02", 2)


def test_an_old_overrule_without_a_card_id_in_a_scene_with_two_cards_is_an_error(data_dir):
    raw(data_dir, "grade", scene_id=S1, card_id="c01-01", setting="work", score=1)
    raw(data_dir, "grade", scene_id=S1, card_id="c01-02", setting="work", score=1)
    raw(data_dir, "overrule", scene_id=S1, score=3)
    with pytest.raises(BookError, match="without a card id, but the scene has more than one card"):
        history.effective_grades(data_dir, SLUG)


def test_an_old_overrule_record_is_accepted_when_reading_but_with_a_wrong_extra_field_it_is_not(data_dir):
    raw(data_dir, "grade", scene_id=S1, card_id="c01-01", setting="work", score=1)
    raw(data_dir, "overrule", scene_id=S1, score=3, extra=1)
    with pytest.raises(BookError, match="bad record at line 2"):
        history.read_records(data_dir, SLUG)


def test_an_undo_removes_every_card_of_the_scene(data_dir):
    grade_pair(data_dir, S1)
    grade(data_dir, S2, "c02-01")
    undo(data_dir, S1)
    assert [(g["scene_id"], g["card_id"]) for g in history.effective_grades(data_dir, SLUG)] == [(S2, "c02-01")]
    assert [s["scene_id"] for s in history.practised_scenes(data_dir, SLUG)] == [S2]


def test_nothing_can_be_overruled_or_undone_after_a_pair_scene_is_undone(data_dir):
    grade_pair(data_dir, S1)
    undo(data_dir, S1)
    with pytest.raises(BookError, match="no grade record before it"):
        overrule(data_dir, S1, 2, "c01-02")
    with pytest.raises(BookError, match="no grade record before it"):
        undo(data_dir, S1)


def test_one_card_of_a_pair_scene_can_be_ungraded_while_the_other_is_graded(data_dir):
    history.append_record(data_dir, SLUG, "ungraded", {"scene_id": S1, "card_id": "c01-01", "setting": "work"})
    grade(data_dir, S1, "c01-02", score=2)
    assert [(g["card_id"], g["score"]) for g in history.effective_grades(data_dir, SLUG)] == [("c01-02", 2)]
    assert [s["card_id"] for s in history.practised_scenes(data_dir, SLUG)] == ["c01-01", "c01-02"]


def test_append_records_writes_a_pair_in_one_call_to_the_log(data_dir, monkeypatch):
    calls = []
    real = storage.append_jsonl_many
    monkeypatch.setattr(storage, "append_jsonl_many", lambda path, records: (calls.append(len(records)), real(path, records)))
    grade_pair(data_dir, S1)
    assert calls == [2]
