import pytest

from bookpractice import config, resume, storage
from bookpractice.errors import BookError
from tests.resume_factory import paragraph, text_run, write_blank_pdf, write_docx, write_text_pdf


def saved(data_dir):
    return storage.resume_path(data_dir).read_text(encoding="utf-8")


# --- tidying and the checks on the text ------------------------------------------------------------

def test_trailing_spaces_go_and_runs_of_blank_lines_shrink():
    text = resume.clean_resume_text("Line one   \n\n\n\n\nLine two \t\n\n\nLine three\r\n")
    assert text == "Line one\n\nLine two\n\nLine three"


def test_windows_and_old_mac_line_endings_become_newlines():
    assert resume.clean_resume_text("a\r\nb\rc") == "a\nb\nc"


def test_two_newlines_are_kept():
    assert resume.clean_resume_text("a\n\nb") == "a\n\nb"


@pytest.mark.parametrize("text", ["", "   ", "\n\n\t\n"])
def test_a_text_with_nothing_in_it_is_refused(text):
    with pytest.raises(BookError) as error:
        resume.clean_resume_text(text)
    assert str(error.value) == config.RESUME_NO_TEXT_MESSAGE


def test_a_text_at_the_limit_is_fine_and_one_over_is_refused():
    assert len(resume.clean_resume_text("a" * config.MAX_RESUME_CHARS)) == config.MAX_RESUME_CHARS
    with pytest.raises(BookError, match="longer than 20000"):
        resume.clean_resume_text("a" * (config.MAX_RESUME_CHARS + 1))


def test_the_limit_is_checked_after_tidying():
    text = "a" * config.MAX_RESUME_CHARS + "   \n\n\n\n\n"
    assert len(resume.clean_resume_text(text)) == config.MAX_RESUME_CHARS


def test_nothing_is_taken_out_of_the_text():
    text = "Jane Doe\njane@example.com | +1 (555) 123-4567 | https://linkedin.com/in/jane"
    assert resume.clean_resume_text(text) == text


# --- import ----------------------------------------------------------------------------------------

def test_import_of_each_file_type_saves_the_text(tmp_path, data_dir):
    sources = {
        "cv.txt": lambda p: p.write_text("Support manager\nLed six people."),
        "cv.md": lambda p: p.write_text("# Support manager\nLed six people."),
        "cv.docx": lambda p: write_docx(p, paragraph(text_run("Support manager")) + paragraph(text_run("Led six people."))),
        "cv.pdf": lambda p: write_text_pdf(p, ["Support manager", "Led six people."]),
    }
    for name, make in sources.items():
        path = tmp_path / name
        make(path)
        result = resume.import_resume(data_dir, path)
        assert result["status"] == "ok" and result["chars"] == len(saved(data_dir))
        assert "Support manager" in saved(data_dir) and "Led six people." in saved(data_dir)


def test_import_keeps_the_text_as_it_is_apart_from_tidying(tmp_path, data_dir):
    path = tmp_path / "cv.txt"
    path.write_text("Jane Doe  \njane@example.com\n\n\n\nManager 2019 - 2023\n")
    result = resume.import_resume(data_dir, path)
    assert saved(data_dir) == "Jane Doe\njane@example.com\n\nManager 2019 - 2023"
    assert result == {"status": "ok", "chars": len(saved(data_dir))}


def test_the_result_has_only_status_and_chars_not_the_text(tmp_path, data_dir):
    path = tmp_path / "cv.txt"
    path.write_text("Secret employer name Acme\nme@x.com")
    result = resume.import_resume(data_dir, path)
    assert set(result) == {"status", "chars"}
    assert "Acme" not in str(result) and "me@x.com" not in str(result)


def test_a_new_import_replaces_the_earlier_resume(tmp_path, data_dir):
    path = tmp_path / "cv.txt"
    path.write_text("First resume")
    resume.import_resume(data_dir, path)
    path.write_text("Second resume")
    resume.import_resume(data_dir, path)
    assert saved(data_dir) == "Second resume"
    assert [p.name for p in storage.resume_path(data_dir).parent.iterdir() if p.name.startswith("resume")] == ["resume.txt"]


def test_a_scanned_pdf_is_refused_and_nothing_is_saved(tmp_path, data_dir):
    with pytest.raises(BookError) as error:
        resume.import_resume(data_dir, write_blank_pdf(tmp_path / "scan.pdf"))
    assert str(error.value) == config.RESUME_NO_TEXT_MESSAGE
    assert not storage.resume_path(data_dir).exists()


def test_a_failed_import_keeps_the_earlier_resume(tmp_path, data_dir):
    good = tmp_path / "cv.txt"
    good.write_text("Earlier resume")
    resume.import_resume(data_dir, good)
    with pytest.raises(BookError):
        resume.import_resume(data_dir, tmp_path / "missing.pdf")
    assert saved(data_dir) == "Earlier resume"


def test_the_debug_log_holds_no_resume_text(tmp_path, data_dir):
    from bookpractice import debuglog
    debuglog.setup(data_dir)
    path = tmp_path / "cv.txt"
    path.write_text("Distinctive employer Zorbax Corp\nreach me at hidden.person@example.com")
    resume.import_resume(data_dir, path)
    debuglog.shutdown()
    log = storage.log_path(data_dir).read_text()
    assert "Zorbax" not in log and "hidden.person" not in log


# --- load ------------------------------------------------------------------------------------------

def test_load_gives_none_without_a_resume(data_dir):
    assert resume.load_resume_text(data_dir) is None


def test_load_gives_the_saved_text(data_dir):
    storage.write_text_atomic(storage.resume_path(data_dir), "Saved text")
    assert resume.load_resume_text(data_dir) == "Saved text"
