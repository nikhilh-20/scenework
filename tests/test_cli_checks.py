import json

import pytest

from scenework import cards, cli, storage
from tests.book_factory import (QUOTE_CURLY, QUOTE_NOT_IN_BOOK, card, make_split_book, write_analyst_reply,
                                write_raw)

SLUG = "demo"
LESSON = "Repeat the last three words of what your counterpart said and then stay silent for a few seconds."


def run(capsys, *args):
    code = cli.main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.fixture
def book(data_dir):
    make_split_book(data_dir, SLUG)
    return data_dir


def data_arg(data_dir):
    return ["--data-dir", str(data_dir)]


# --- cards check ---------------------------------------------------------------------------------

def test_cards_check_prints_the_result_as_one_json_line(book, capsys):
    write_analyst_reply(book, SLUG, 2, 1, [card(quote=QUOTE_CURLY)])
    code, out, err = run(capsys, "cards", "check", SLUG, "2", "1", *data_arg(book))
    assert code == 0 and err == "" and out.count("\n") == 1
    assert json.loads(out) == {"status": "accepted", "chapter": 2, "attempt": 1, "cards_kept": 1, "problems": []}


def test_retry_is_a_normal_result_with_exit_zero(book, capsys):
    write_analyst_reply(book, SLUG, 2, 1, [card(quote=QUOTE_NOT_IN_BOOK)])
    code, out, _ = run(capsys, "cards", "check", SLUG, "2", "1", *data_arg(book))
    assert code == 0 and json.loads(out)["status"] == "retry"


def test_failed_is_a_normal_result_with_exit_zero(book, capsys):
    code, out, _ = run(capsys, "cards", "check", SLUG, "2", "3", *data_arg(book))
    assert code == 0 and json.loads(out)["status"] == "failed"


def test_cards_check_with_attempt_out_of_range_exits_one(book, capsys):
    code, out, err = run(capsys, "cards", "check", SLUG, "2", "4", *data_arg(book))
    assert code == 1 and out == ""
    assert err == ("Could not check the cards: The attempt number must be from 1 to 3. "
                   f"Details are in {storage.log_path(book)}.\n")


def test_cards_check_with_bad_slug_exits_one(book, capsys):
    code, _, err = run(capsys, "cards", "check", "../x", "2", "1", *data_arg(book))
    assert code == 1 and err.startswith("Could not check the cards: The book name is not valid")


def test_non_integer_chapter_is_a_usage_error(book, capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["cards", "check", SLUG, "two", "1", *data_arg(book)])
    assert exit_info.value.code == 2


def test_missing_arguments_are_a_usage_error(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["cards", "check", SLUG])
    assert exit_info.value.code == 2


def test_cards_internal_error_exits_three_without_traceback(book, capsys, monkeypatch):
    def explode(*args):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(cards, "check_chapter", explode)
    code, out, err = run(capsys, "cards", "check", SLUG, "2", "1", *data_arg(book))
    assert code == 3 and out == ""
    assert err == ("Could not check the cards because of an internal error. "
                   f"Details are in {storage.log_path(book)}.\n")
    assert "secret detail" not in err and "Traceback" in storage.log_path(book).read_text()


# --- cards reset ---------------------------------------------------------------------------------------

def test_cards_reset_prints_the_count_and_moves_files(book, capsys):
    write_analyst_reply(book, SLUG, 2, 1, [card(quote=QUOTE_CURLY)])
    cards.check_chapter(book, SLUG, 2, 1)
    code, out, err = run(capsys, "cards", "reset", SLUG, "2", *data_arg(book))
    assert code == 0 and err == ""
    assert json.loads(out) == {"status": "reset", "chapter": 2, "superseded": 2}
    assert not storage.cards_path(book, SLUG, 2).exists()


def test_cards_reset_on_a_fresh_chapter_moves_nothing(book, capsys):
    code, out, _ = run(capsys, "cards", "reset", SLUG, "2", *data_arg(book))
    assert code == 0 and json.loads(out)["superseded"] == 0


def test_cards_reset_unknown_chapter_exits_one(book, capsys):
    code, _, err = run(capsys, "cards", "reset", SLUG, "9", *data_arg(book))
    assert code == 1 and err.startswith("Could not reset the chapter: The book has no chapter 9.")


def test_cards_reset_bad_slug_exits_one(book, capsys):
    code, _, err = run(capsys, "cards", "reset", "../x", "2", *data_arg(book))
    assert code == 1 and "book name is not valid" in err


# --- recall check -------------------------------------------------------------------------------------

def prepare_cards(data_dir):
    write_analyst_reply(data_dir, SLUG, 2, 1, [card(quote=QUOTE_CURLY)])
    cards.check_chapter(data_dir, SLUG, 2, 1)


def test_recall_check_success(book, capsys):
    prepare_cards(book)
    write_raw(storage.raw_recall_path(book, SLUG, 2),
              {"chapter": 2, "lessons": [{"lesson": LESSON, "practicable": True, "covered_by": []}]})
    code, out, err = run(capsys, "recall", "check", SLUG, "2", *data_arg(book))
    assert code == 0 and err == ""
    assert json.loads(out) == {"status": "ok", "chapter": 2, "practicable": 1, "covered": 0, "gaps": [LESSON]}


def test_recall_check_problems_are_joined_in_the_message(book, capsys):
    prepare_cards(book)
    write_raw(storage.raw_recall_path(book, SLUG, 2),
              {"chapter": 2, "lessons": [{"lesson": LESSON, "practicable": True, "covered_by": ["zzz"]},
                                         {"lesson": "not in file", "practicable": True, "covered_by": []}]})
    code, out, err = run(capsys, "recall", "check", SLUG, "2", *data_arg(book))
    assert code == 1 and out == ""
    assert err.startswith("Could not check the recall: lesson 1 covered_by names an unknown card id: zzz; ")
    assert "lesson 2 has 3 words" in err
    assert err.endswith(f". Details are in {storage.log_path(book)}.\n")


def test_recall_check_without_a_raw_file_exits_one(book, capsys):
    prepare_cards(book)
    code, _, err = run(capsys, "recall", "check", SLUG, "2", *data_arg(book))
    assert code == 1 and "File not found" in err


def test_recall_check_with_unknown_chapter_exits_one(book, capsys):
    code, _, err = run(capsys, "recall", "check", SLUG, "9", *data_arg(book))
    assert code == 1 and "The book has no chapter 9." in err


# --- book status ----------------------------------------------------------------------------------------

def test_book_status_prints_json(book, capsys):
    code, out, err = run(capsys, "book", "status", SLUG, *data_arg(book))
    assert code == 0 and err == ""
    result = json.loads(out)
    assert result["book"] == SLUG and [c["number"] for c in result["chapters"]] == [1, 2]


def test_book_status_of_unknown_book_exits_one(data_dir, capsys):
    code, out, err = run(capsys, "book", "status", "nothing", *data_arg(data_dir))
    assert code == 1 and out == ""
    assert err.startswith("Could not read the book status: No split book found with the name nothing.")


def test_book_status_with_bad_slug_exits_one(data_dir, capsys):
    code, _, err = run(capsys, "book", "status", "Bad Slug", *data_arg(data_dir))
    assert code == 1 and "book name is not valid" in err


# --- command table ---------------------------------------------------------------------------------------------

def test_every_command_comes_from_the_one_table():
    assert set(cli.COMMANDS) == {"split", "cards reset", "cards check", "recall check", "book status",
                                  "profile check", "profile resume", "ranking reset", "ranking check", "focus reset",
                                  "focus check", "scene prepare", "scene check-brief", "scene start", "scene status", "scene abandon",
                                  "scene finish", "scene grade", "scene check-ideal", "scene accept-ideal",
                                  "scene overrule", "scene undo",
                                  "practice summary", "progress", "book list", "voice on", "voice off", "voice status"}
    assert {key: command.action for key, command in cli.COMMANDS.items()} == {
        "split": "split the book", "cards reset": "reset the chapter", "cards check": "check the cards",
        "recall check": "check the recall", "book status": "read the book status",
        "profile check": "check the profile", "profile resume": "save the resume",
        "ranking reset": "reset the ranking",
        "ranking check": "check the ranking", "focus reset": "reset the focus", "focus check": "check the focus",
        "scene prepare": "prepare the scene",
        "scene check-brief": "check the scene brief", "scene start": "start the scene",
        "scene status": "read the scene status", "scene abandon": "abandon the scene",
        "scene finish": "finish the scene", "scene grade": "grade the scene",
        "scene check-ideal": "check the ideal conversation", "scene accept-ideal": "accept the ideal conversation",
        "scene overrule": "overrule the grade", "scene undo": "undo the grade",
        "practice summary": "summarise the practice", "progress": "show the progress", "book list": "list the books",
        "voice on": "turn on the voice", "voice off": "turn off the voice", "voice status": "read the voice setting"}


def test_unknown_group_is_a_usage_error():
    with pytest.raises(SystemExit):
        cli.main(["cards", "grade", SLUG])


def test_log_setup_failure_names_the_command(tmp_path, capsys):
    not_a_folder = tmp_path / "file"
    not_a_folder.write_text("x")
    code, _, err = run(capsys, "book", "status", SLUG, "--data-dir", str(not_a_folder))
    assert code == 3 and err == ("Could not read the book status because of an internal error. "
                                 "The debug log could not be started (NotADirectoryError).\n")
