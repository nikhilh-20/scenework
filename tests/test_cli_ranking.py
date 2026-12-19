import json

import pytest

from bookpractice import cli, profile, ranking, storage
from tests.book_factory import (PROFILE, group, make_split_book, write_cards_file, write_profile,
                                write_ranking_reply)

SLUG = "demo"


def run(capsys, *args):
    code = cli.main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def data_arg(data_dir):
    return ["--data-dir", str(data_dir)]


@pytest.fixture
def book(data_dir):
    make_split_book(data_dir, SLUG)
    write_profile(data_dir)
    write_cards_file(data_dir, SLUG, 1, ["c01-01", "c01-02"])
    return data_dir


# --- profile check ---------------------------------------------------------------------------------

def test_profile_check_prints_status_and_hash(book, capsys):
    code, out, err = run(capsys, "profile", "check", *data_arg(book))
    assert code == 0 and err == "" and out.count("\n") == 1
    assert json.loads(out) == {"status": "ok", "profile_sha256": profile.profile_sha256(book), "resume": False}


def test_profile_check_of_a_missing_profile_exits_one(data_dir, capsys):
    code, out, err = run(capsys, "profile", "check", *data_arg(data_dir))
    assert code == 1 and out == ""
    assert err == (f"Could not check the profile: File not found: {storage.profile_path(data_dir)}. "
                   f"Details are in {storage.log_path(data_dir)}.\n")


def test_profile_check_lists_every_problem(data_dir, capsys):
    write_profile(data_dir, {"work": "", "extra": "x"})
    code, _, err = run(capsys, "profile", "check", *data_arg(data_dir))
    assert code == 1
    assert "profile: missing key(s) daily_life, improve" in err and "profile work is empty" in err


def test_profile_check_internal_error_exits_three(data_dir, capsys, monkeypatch):
    def explode(*args):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(profile, "check_profile", explode)
    code, out, err = run(capsys, "profile", "check", *data_arg(data_dir))
    assert code == 3 and out == "" and "secret detail" not in err and "Traceback" not in err
    assert err.startswith("Could not check the profile because of an internal error.")


def test_profile_check_rejects_an_extra_argument(data_dir):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["profile", "check", "extra", *data_arg(data_dir)])
    assert exit_info.value.code == 2


# --- ranking check -------------------------------------------------------------------------------------

def test_ranking_check_accepted_prints_one_json_line(book, capsys):
    write_ranking_reply(book, SLUG, 1, [group("c01-01", ["c01-02"])])
    code, out, err = run(capsys, "ranking", "check", SLUG, "1", *data_arg(book))
    assert code == 0 and err == "" and out.count("\n") == 1
    assert json.loads(out) == {"status": "accepted", "attempt": 1, "active": ["c01-01"],
                               "active_techniques": ["Technique c01-01"], "problems": []}


def test_ranking_retry_is_a_normal_result_with_exit_zero(book, capsys):
    write_ranking_reply(book, SLUG, 1, [group("c01-01")])
    code, out, _ = run(capsys, "ranking", "check", SLUG, "1", *data_arg(book))
    result = json.loads(out)
    assert code == 0 and result["status"] == "retry"
    assert result["problems"] == ["card ids missing from every group: c01-02"]


def test_ranking_failed_exits_one_with_the_problems(book, capsys):
    write_ranking_reply(book, SLUG, 3, [group("c01-01")])
    code, out, err = run(capsys, "ranking", "check", SLUG, "3", *data_arg(book))
    assert code == 1 and out == ""
    assert err == ("Could not check the ranking: The ranker's answer was rejected on every attempt. "
                   f"The reasons are in checks.jsonl. Details are in {storage.log_path(book)}.\n")
    assert "c01-02" not in err
    reasons = [json.loads(line) for line in storage.checks_log_path(book, SLUG).read_text().splitlines()]
    assert [r["problem"] for r in reasons if r["check"] == "ranking_problem"] == [
        "card ids missing from every group: c01-02"]
    assert not storage.ranking_path(book, SLUG).exists()


def test_ranking_check_with_empty_cards_files_exits_one(data_dir, capsys):
    make_split_book(data_dir, SLUG)
    write_profile(data_dir)
    write_cards_file(data_dir, SLUG, 1, [])
    code, out, err = run(capsys, "ranking", "check", SLUG, "1", *data_arg(data_dir))
    assert code == 1 and out == "" and err.startswith("Could not check the ranking: There are no cards to rank.")


def test_ranking_check_attempt_out_of_range_exits_one(book, capsys):
    code, out, err = run(capsys, "ranking", "check", SLUG, "4", *data_arg(book))
    assert code == 1 and out == ""
    assert err.startswith("Could not check the ranking: The attempt number must be from 1 to 3.")


def test_ranking_check_with_a_missing_profile_exits_one(book, capsys):
    storage.profile_path(book).unlink()
    code, _, err = run(capsys, "ranking", "check", SLUG, "1", *data_arg(book))
    assert code == 1 and err.startswith("Could not check the ranking: File not found")


def test_ranking_check_with_bad_slug_exits_one(book, capsys):
    code, _, err = run(capsys, "ranking", "check", "../x", "1", *data_arg(book))
    assert code == 1 and "book name is not valid" in err


def test_ranking_check_with_non_integer_attempt_is_a_usage_error(book):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["ranking", "check", SLUG, "one", *data_arg(book)])
    assert exit_info.value.code == 2


def test_ranking_check_with_missing_arguments_is_a_usage_error():
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["ranking", "check", SLUG])
    assert exit_info.value.code == 2


def test_ranking_check_internal_error_exits_three_without_traceback(book, capsys, monkeypatch):
    def explode(*args):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(ranking, "check_ranking", explode)
    code, out, err = run(capsys, "ranking", "check", SLUG, "1", *data_arg(book))
    assert code == 3 and out == ""
    assert err == ("Could not check the ranking because of an internal error. "
                   f"Details are in {storage.log_path(book)}.\n")
    assert "secret detail" in storage.log_path(book).read_text()


# --- ranking reset ----------------------------------------------------------------------------------------

def test_ranking_reset_prints_how_many_files_moved(book, capsys):
    write_ranking_reply(book, SLUG, 1, [group("c01-01", ["c01-02"])])
    run(capsys, "ranking", "check", SLUG, "1", *data_arg(book))
    code, out, err = run(capsys, "ranking", "reset", SLUG, *data_arg(book))
    assert code == 0 and err == "" and json.loads(out) == {"status": "reset", "superseded": 2}


def test_ranking_reset_of_an_unknown_book_exits_one(data_dir, capsys):
    code, out, err = run(capsys, "ranking", "reset", "nothing", *data_arg(data_dir))
    assert code == 1 and out == ""
    assert err.startswith("Could not reset the ranking: No split book found with the name nothing.")


# --- book status -----------------------------------------------------------------------------------------------

def test_book_status_shows_profile_and_ranking(book, capsys):
    code, out, _ = run(capsys, "book", "status", SLUG, *data_arg(book))
    result = json.loads(out)
    assert code == 0 and result["profile"] is True and result["ranking"] == "missing"
    write_ranking_reply(book, SLUG, 1, [group("c01-01", ["c01-02"])])
    run(capsys, "ranking", "check", SLUG, "1", *data_arg(book))
    write_profile(book, {**PROFILE, "work": "New job."})
    _, out, _ = run(capsys, "book", "status", SLUG, *data_arg(book))
    assert json.loads(out)["ranking"] == "stale"
