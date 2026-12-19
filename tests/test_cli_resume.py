import json
import subprocess
import sys

import pytest

from bookpractice import cli, config, profile, storage
from tests.book_factory import write_profile
from tests.resume_factory import write_blank_pdf, write_docx, write_text_pdf, paragraph, text_run


def run(capsys, *args):
    code = cli.main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_resume_command_prints_one_json_line_without_the_text(tmp_path, data_dir, capsys):
    path = tmp_path / "cv.txt"
    path.write_text("Employer Zorbax\nme@x.com +1 555 123 4567 www.me.dev")
    code, out, err = run(capsys, "profile", "resume", str(path), "--data-dir", str(data_dir))
    assert code == 0 and err == "" and out.count("\n") == 1
    result = json.loads(out)
    assert result == {"status": "ok", "chars": len(storage.resume_path(data_dir).read_text())}
    assert "Zorbax" not in out and "me@x.com" not in out and "555" not in out


def test_resume_command_works_for_pdf_and_docx(tmp_path, data_dir, capsys):
    pdf = write_text_pdf(tmp_path / "cv.pdf", ["Team lead at a small firm"])
    assert run(capsys, "profile", "resume", str(pdf), "--data-dir", str(data_dir))[0] == 0
    docx = write_docx(tmp_path / "cv.docx", paragraph(text_run("Manager of vendors")))
    assert run(capsys, "profile", "resume", str(docx), "--data-dir", str(data_dir))[0] == 0
    assert "Manager of vendors" in storage.resume_path(data_dir).read_text()


def test_missing_file_exits_one_with_a_plain_message(tmp_path, data_dir, capsys):
    code, out, err = run(capsys, "profile", "resume", str(tmp_path / "none.pdf"), "--data-dir", str(data_dir))
    assert code == 1 and out == ""
    assert err == ("Could not save the resume: The resume file was not found. "
                   f"Details are in {storage.log_path(data_dir)}.\n")


def test_old_doc_file_exits_one_with_its_own_message(tmp_path, data_dir, capsys):
    path = tmp_path / "cv.doc"
    path.write_bytes(b"x")
    code, _, err = run(capsys, "profile", "resume", str(path), "--data-dir", str(data_dir))
    assert code == 1 and "Old .doc files are not supported. Save it as PDF or DOCX and try again." in err


def test_scanned_pdf_exits_one(tmp_path, data_dir, capsys):
    code, _, err = run(capsys, "profile", "resume", str(write_blank_pdf(tmp_path / "s.pdf")), "--data-dir", str(data_dir))
    assert code == 1 and "No text was found in the file." in err and "Traceback" not in err


def test_damaged_pdf_exits_one_without_a_traceback(tmp_path, data_dir, capsys):
    path = tmp_path / "cv.pdf"
    path.write_bytes(b"%PDF-1.4 junk")
    code, out, err = run(capsys, "profile", "resume", str(path), "--data-dir", str(data_dir))
    assert code == 1 and out == "" and "Traceback" not in err and err.startswith("Could not save the resume: ")


def test_unexpected_failure_exits_three_and_hides_the_detail(tmp_path, data_dir, capsys, monkeypatch):
    def explode(*args):
        raise RuntimeError("secret detail")

    monkeypatch.setattr("bookpractice.resume.import_resume", explode)
    path = tmp_path / "cv.txt"
    path.write_text("x")
    code, out, err = run(capsys, "profile", "resume", str(path), "--data-dir", str(data_dir))
    assert code == 3 and out == "" and "secret detail" not in err
    assert err.startswith("Could not save the resume because of an internal error.")


def test_resume_command_needs_a_path(capsys):
    with pytest.raises(SystemExit) as info:
        cli.main(["profile", "resume"])
    assert info.value.code == 2


def test_profile_check_reports_the_resume_after_the_command_ran(tmp_path, data_dir, capsys):
    write_profile(data_dir)
    assert json.loads(run(capsys, "profile", "check", "--data-dir", str(data_dir))[1])["resume"] is False
    path = tmp_path / "cv.txt"
    path.write_text("Some resume")
    run(capsys, "profile", "resume", str(path), "--data-dir", str(data_dir))
    result = json.loads(run(capsys, "profile", "check", "--data-dir", str(data_dir))[1])
    assert result["resume"] is True and result["profile_sha256"] == profile.profile_sha256(data_dir)


def test_module_entry_point_exit_codes(tmp_path):
    """Run `python -m bookpractice profile resume` as a real process."""
    data_dir = tmp_path / "data"
    cv = tmp_path / "cv.txt"
    cv.write_text("Manager. mail me@x.com")
    ok = subprocess.run([sys.executable, "-m", "bookpractice", "profile", "resume", str(cv), "--data-dir", str(data_dir)],
                        cwd=config.PROJECT_ROOT, capture_output=True, text=True)
    assert ok.returncode == 0 and json.loads(ok.stdout) == {"status": "ok", "chars": len(cv.read_text())} and ok.stderr == ""
    bad = subprocess.run([sys.executable, "-m", "bookpractice", "profile", "resume", str(tmp_path / "x.pdf"),
                          "--data-dir", str(data_dir)], cwd=config.PROJECT_ROOT, capture_output=True, text=True)
    assert bad.returncode == 1 and bad.stdout == "" and "Traceback" not in bad.stderr
