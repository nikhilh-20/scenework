import json
import subprocess
import sys

import pytest

from bookpractice import cli, config, splitter, storage
from tests.epub_factory import standard_book
from tests.pdf_factory import Mark, chapter_page, write_book_pdf


def run_cli(args, capsys):
    code = cli.main(args)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_success_prints_one_json_line_and_exits_zero(epub_path, data_dir, capsys):
    standard_book(epub_path, key_lessons="b")
    code, out, err = run_cli(["split", str(epub_path), "--data-dir", str(data_dir)], capsys)
    assert code == 0 and err == ""
    assert out.count("\n") == 1
    assert json.loads(out) == {"book": "test-book", "chapters": 3, "chapters_with_key_lessons": 2,
                               "skipped": ["Acknowledgments", "Index"]}


def test_a_pdf_book_is_split_from_the_command_line(tmp_path, data_dir, capsys):
    path = write_book_pdf(tmp_path / "book.pdf", [chapter_page(1, "First Idea")], [Mark("1. First Idea", 1)])
    code, out, err = run_cli(["split", str(path), "--data-dir", str(data_dir)], capsys)
    assert code == 0 and err == ""
    assert json.loads(out) == {"book": "book", "chapters": 1, "chapters_with_key_lessons": 0, "skipped": []}


def test_pypdf_warnings_about_a_damaged_pdf_stay_out_of_the_user_output(tmp_path, data_dir, capsys):
    path = write_book_pdf(tmp_path / "book.pdf", [chapter_page(1, "First Idea")], [Mark("1. First Idea", 1)])
    data = path.read_bytes()
    marker = data.rindex(b"startxref\n") + len(b"startxref\n")
    path.write_bytes(data[:marker] + b"7" + data[marker:])      # a wrong cross-reference table offset
    code, out, err = run_cli(["split", str(path), "--data-dir", str(data_dir)], capsys)
    assert code == 0 and err == ""
    assert "startxref" in storage.log_path(data_dir).read_text()


def test_success_writes_the_debug_log(epub_path, data_dir, capsys):
    standard_book(epub_path)
    run_cli(["split", str(epub_path), "--data-dir", str(data_dir)], capsys)
    assert "wrote file" in storage.log_path(data_dir).read_text()


def test_book_error_exits_one_with_plain_message(tmp_path, data_dir, capsys):
    book = tmp_path / "b.mobi"
    book.write_bytes(b"x")
    code, out, err = run_cli(["split", str(book), "--data-dir", str(data_dir)], capsys)
    assert code == 1 and out == ""
    assert err == ("Could not split the book: Unsupported book file type '.mobi'. Use an EPUB or a PDF. "
                   f"Details are in {storage.log_path(data_dir)}.\n")
    assert "Traceback" not in err


def test_failed_check_exits_one(epub_path, data_dir, capsys):
    epub_path.write_text("not a zip")
    code, _, err = run_cli(["split", str(epub_path), "--data-dir", str(data_dir)], capsys)
    assert code == 1 and err.startswith("Could not split the book: ")


def test_internal_error_exits_two_and_hides_the_traceback(epub_path, data_dir, capsys, monkeypatch):
    def explode(*args):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(splitter, "split_book", explode)
    code, out, err = run_cli(["split", str(epub_path), "--data-dir", str(data_dir)], capsys)
    assert code == 3 and out == ""
    assert err == ("Could not split the book because of an internal error. "
                   f"Details are in {storage.log_path(data_dir)}.\n")
    assert "Traceback" not in err and "secret internal detail" not in err
    log = storage.log_path(data_dir).read_text()
    assert "Traceback" in log and "RuntimeError: secret internal detail" in log


def test_log_setup_failure_prints_no_log_pointer_and_no_traceback(epub_path, tmp_path, capsys):
    not_a_folder = tmp_path / "file"
    not_a_folder.write_text("x")
    code, out, err = run_cli(["split", str(epub_path), "--data-dir", str(not_a_folder)], capsys)
    assert code == 3 and out == ""
    assert err == ("Could not split the book because of an internal error. "
                   "The debug log could not be started (NotADirectoryError).\n")
    assert "Details are in" not in err and "Traceback" not in err and str(not_a_folder) not in err


def test_exit_codes_are_distinct():
    assert len({cli.EXIT_OK, cli.EXIT_BOOK_ERROR, cli.EXIT_INTERNAL_ERROR, 2}) == 4


def test_default_data_dir_comes_from_config():
    args = cli._build_parser().parse_args(["split", "x.epub"])
    assert args.data_dir == str(config.DEFAULT_DATA_DIR)


def test_missing_arguments_are_a_usage_error(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main([])
    assert exit_info.value.code == 2


def test_unknown_command_is_a_usage_error(capsys):
    with pytest.raises(SystemExit):
        cli.main(["cards", "x.epub"])


def test_module_entry_point_exit_codes(epub_path, tmp_path):
    """Run `python -m bookpractice` as a real process to check exit codes and streams."""
    data_dir = tmp_path / "data"
    standard_book(epub_path)
    ok = subprocess.run([sys.executable, "-m", "bookpractice", "split", str(epub_path), "--data-dir", str(data_dir)],
                        cwd=config.PROJECT_ROOT, capture_output=True, text=True)
    assert ok.returncode == 0 and json.loads(ok.stdout)["book"] == "test-book" and ok.stderr == ""
    pdf = tmp_path / "b.pdf"
    pdf.write_bytes(b"%PDF")
    bad = subprocess.run([sys.executable, "-m", "bookpractice", "split", str(pdf), "--data-dir", str(data_dir)],
                         cwd=config.PROJECT_ROOT, capture_output=True, text=True)
    assert bad.returncode == 1 and bad.stdout == "" and "Traceback" not in bad.stderr
