import json

import pytest

from bookpractice import recall, storage
from bookpractice.errors import BookError, SchemaError
from tests.book_factory import QUOTE_CURLY, card, make_split_book, write_analyst_reply, write_raw

SLUG = "demo"
LESSON_ONE = "Repeat the last three words of what your counterpart said and then stay silent for a few seconds."
LESSON_TWO = "Rapport comes from patience and genuine curiosity about the other person in every conversation."


@pytest.fixture
def book(data_dir):
    """A book whose chapter 2 has key lessons and one accepted card (id c02-01)."""
    make_split_book(data_dir, SLUG)
    write_analyst_reply(data_dir, SLUG, 2, 1, [card(quote=QUOTE_CURLY)])
    from bookpractice import cards
    assert cards.check_chapter(data_dir, SLUG, 2, 1)["status"] == "accepted"
    return data_dir


def lesson(text=LESSON_ONE, practicable=True, covered_by=("c02-01",)):
    return {"lesson": text, "practicable": practicable, "covered_by": list(covered_by)}


def write_report(data_dir, lessons, chapter=2):
    return write_raw(storage.raw_recall_path(data_dir, SLUG, chapter), {"chapter": chapter, "lessons": lessons})


def problems_of(data_dir, chapter=2):
    with pytest.raises(SchemaError) as error:
        recall.check_recall(data_dir, SLUG, chapter)
    return error.value.problems


def checks_records(data_dir):
    path = storage.checks_log_path(data_dir, SLUG)
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# --- success --------------------------------------------------------------------------------------

def test_result_counts_and_gaps(book):
    write_report(book, [lesson(), lesson(LESSON_TWO, practicable=True, covered_by=())])
    assert recall.check_recall(book, SLUG, 2) == {"status": "ok", "chapter": 2, "practicable": 2,
                                                  "covered": 1, "gaps": [LESSON_TWO]}


def test_recall_file_is_written(book):
    write_report(book, [lesson(), lesson(LESSON_TWO, practicable=True, covered_by=())])
    recall.check_recall(book, SLUG, 2)
    data = json.loads(storage.recall_path(book, SLUG, 2).read_text(encoding="utf-8"))
    assert data == {"schema_version": 1, "chapter": 2,
                    "lessons": [lesson(), lesson(LESSON_TWO, practicable=True, covered_by=())],
                    "practicable": 2, "covered": 1, "gaps": [LESSON_TWO]}


def test_not_practicable_lessons_are_never_gaps_or_counted(book):
    write_report(book, [lesson(LESSON_ONE), lesson(LESSON_TWO, practicable=False, covered_by=())])
    result = recall.check_recall(book, SLUG, 2)
    assert (result["practicable"], result["covered"], result["gaps"]) == (1, 1, [])


def test_not_practicable_lesson_with_a_covering_card_is_not_counted_as_covered(book):
    write_report(book, [lesson(LESSON_ONE, practicable=False), lesson(LESSON_TWO, covered_by=())])
    result = recall.check_recall(book, SLUG, 2)
    assert (result["practicable"], result["covered"], result["gaps"]) == (1, 0, [LESSON_TWO])


def test_every_practicable_lesson_covered_has_no_gaps(book):
    write_report(book, [lesson(), lesson(LESSON_TWO)])
    assert recall.check_recall(book, SLUG, 2)["gaps"] == []


def test_curly_quote_and_spacing_differences_in_a_lesson_still_match(data_dir):
    lines = ["KEY LESSONS", "Don’t  split the difference — keep   talking until they    explain what matters most."]
    make_split_book(data_dir, SLUG, key_lessons={2: lines})
    write_analyst_reply(data_dir, SLUG, 2, 1, [card(quote=QUOTE_CURLY)])
    from bookpractice import cards
    cards.check_chapter(data_dir, SLUG, 2, 1)
    text = "Don't split the difference - keep talking until they explain what matters most."
    write_report(data_dir, [lesson(text)])
    assert recall.check_recall(data_dir, SLUG, 2)["status"] == "ok"


def test_success_is_logged(book):
    write_report(book, [lesson()])
    recall.check_recall(book, SLUG, 2)
    [record] = [r for r in checks_records(book) if r["check"] == "recall_result"]
    assert record["status"] == "ok" and record["chapter"] == 2 and record["gaps"] == []
    assert (record["practicable"], record["covered"]) == (1, 1) and "time" in record


# --- problems ---------------------------------------------------------------------------------------

def test_unknown_card_id(book):
    write_report(book, [lesson(covered_by=("c02-09",))])
    assert any("unknown card id: c02-09" in p for p in problems_of(book))


def test_card_id_of_another_chapter_is_unknown(book):
    write_report(book, [lesson(covered_by=("c03-01",))])
    assert any("unknown card id" in p for p in problems_of(book))


def test_lesson_not_in_key_lessons_and_the_problem_names_the_lesson(book):
    made_up = "This lesson was made up and does not appear in the key lessons file at all."
    write_report(book, [lesson(made_up)])
    assert f"lesson 1 is not found in the key lessons file: {made_up}" in problems_of(book)


def test_lesson_from_the_chapter_text_instead_of_key_lessons_is_rejected(book):
    write_report(book, [lesson("Never use it more than a few times in one conversation or it will sound like a trick.")])
    assert any("not found in the key lessons file" in p for p in problems_of(book))


def test_lesson_word_limits(book):
    short = "Repeat the last three words"
    write_report(book, [lesson(short)])
    assert any("has 5 words" in p for p in problems_of(book))


def test_lesson_longer_than_sixty_words(data_dir):
    long_line = " ".join(f"word{i}" for i in range(61))
    make_split_book(data_dir, SLUG, key_lessons={2: ["KEY LESSONS", long_line]})
    write_analyst_reply(data_dir, SLUG, 2, 1, [card(quote=QUOTE_CURLY)])
    from bookpractice import cards
    cards.check_chapter(data_dir, SLUG, 2, 1)
    write_report(data_dir, [lesson(long_line)])
    assert any("has 61 words" in p for p in problems_of(data_dir))


@pytest.mark.parametrize("text", ["Repeat the last three words ... then stay silent", "Repeat the last three words … then stay silent"])
def test_lesson_with_ellipsis(book, text):
    write_report(book, [lesson(text)])
    assert any("ellipsis" in p for p in problems_of(book))


def test_chapter_without_key_lessons_file(data_dir):
    make_split_book(data_dir, SLUG, key_lessons={})
    write_analyst_reply(data_dir, SLUG, 2, 1, [card(quote=QUOTE_CURLY)])
    from bookpractice import cards
    cards.check_chapter(data_dir, SLUG, 2, 1)
    assert problems_of(data_dir) == ["Chapter 2 has no key lessons file"]


def test_missing_cards_file(data_dir):
    make_split_book(data_dir, SLUG)
    assert problems_of(data_dir) == ["Chapter 2 has no cards file yet"]


def test_missing_raw_report(book):
    assert "File not found" in problems_of(book)[0]


def test_unknown_chapter_is_a_book_error(book):
    with pytest.raises(BookError, match="has no chapter 7"):
        recall.check_recall(book, SLUG, 7)


def test_book_not_split(data_dir):
    with pytest.raises(BookError, match="No split book found"):
        recall.check_recall(data_dir, "nothing", 2)


@pytest.mark.parametrize("report, expected", [
    ({"chapter": 2}, "missing key(s) lessons"),
    ({"lessons": [lesson()]}, "missing key(s) chapter"),
    ({"chapter": 2, "lessons": [lesson()], "extra": 1}, "unexpected key(s) extra"),
    ({"chapter": True, "lessons": [lesson()]}, "chapter must be an integer"),
    ({"chapter": 3, "lessons": [lesson()]}, "chapter must be 2, got 3"),
    ({"chapter": 2, "lessons": []}, "lessons must be a non-empty list"),
    ({"chapter": 2, "lessons": "text"}, "lessons must be a non-empty list"),
    ({"chapter": 2, "lessons": ["text"]}, "lesson 1 must be an object"),
    ({"chapter": 2, "lessons": [{"lesson": LESSON_ONE, "practicable": True}]}, "lesson 1: missing key(s) covered_by"),
    ({"chapter": 2, "lessons": [{**lesson(), "why": "x"}]}, "lesson 1: unexpected key(s) why"),
    ({"chapter": 2, "lessons": [lesson(LESSON_ONE, practicable="yes")]}, "practicable must be true or false"),
    ({"chapter": 2, "lessons": [lesson(LESSON_ONE, practicable=1)]}, "practicable must be true or false"),
    ({"chapter": 2, "lessons": [{**lesson(), "covered_by": "c02-01"}]}, "covered_by must be a list"),
    ({"chapter": 2, "lessons": [{**lesson(), "covered_by": [5]}]}, "not a string"),
    ({"chapter": 2, "lessons": [lesson("")]}, "lesson 1 is empty"),
    ({"chapter": 2, "lessons": [lesson(5)]}, "lesson 1 must be a string"),
])
def test_report_format_problems(book, report, expected):
    write_raw(storage.raw_recall_path(book, SLUG, 2), report)
    assert any(expected in p for p in problems_of(book))


def test_all_problems_are_listed_together_and_nothing_is_written(book):
    write_report(book, [lesson(covered_by=("zzz",)), lesson("not in file")])
    problems = problems_of(book)
    assert len(problems) >= 3
    assert not storage.recall_path(book, SLUG, 2).exists()


def test_failure_is_logged_with_its_problems(book):
    write_report(book, [lesson(covered_by=("zzz",))])
    problems = problems_of(book)
    [record] = [r for r in checks_records(book) if r["check"] == "recall_result"]
    assert record["status"] == "rejected" and record["problems"] == problems


def test_fenced_report_is_rejected(book):
    write_raw(storage.raw_recall_path(book, SLUG, 2), '```json\n{"chapter": 2, "lessons": []}\n```')
    assert problems_of(book)


def test_repeated_card_id_in_covered_by_is_rejected_once_per_id(book):
    write_report(book, [lesson(covered_by=("c02-01", "c02-01", "c02-01"))])
    assert problems_of(book) == ["lesson 1 covered_by repeats the card id: c02-01"]


def test_two_different_lessons_may_name_the_same_card(book):
    write_report(book, [lesson(), lesson(LESSON_TWO)])
    assert recall.check_recall(book, SLUG, 2)["covered"] == 2


def test_each_call_logs_exactly_one_recall_result(book):
    write_report(book, [lesson(covered_by=("zzz",))])
    problems_of(book)
    write_report(book, [lesson()])
    recall.check_recall(book, SLUG, 2)
    results = [r for r in checks_records(book) if r["check"] == "recall_result"]
    assert [r["status"] for r in results] == ["rejected", "ok"]


def test_recall_decisions_are_logged_at_debug_level(book, caplog):
    import logging
    write_report(book, [lesson(covered_by=("zzz",))])
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        problems_of(book)
        write_report(book, [lesson()])
        recall.check_recall(book, SLUG, 2)
    assert "recall report rejected with 1 problems" in caplog.text
    assert "recall accepted, 1 practicable, 1 covered, 0 gaps" in caplog.text
    assert "1 cards to match against" in caplog.text
