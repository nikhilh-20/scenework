import json
import logging

import pytest

from bookpractice import config, splitter, storage
from bookpractice.errors import BookError
from tests.epub_factory import Toc, build_epub, chapter_body, standard_book, words, xhtml


def split(epub_path, data_dir):
    return splitter.split_book(epub_path, data_dir)


def out_dir(data_dir, slug="test-book"):
    return data_dir / "books" / slug


def manifest(data_dir, slug="test-book"):
    return json.loads((out_dir(data_dir, slug) / "book.json").read_text(encoding="utf-8"))


# --- success --------------------------------------------------------------------------

def test_summary_and_files(epub_path, data_dir):
    standard_book(epub_path, key_lessons="b")
    summary = split(epub_path, data_dir)
    assert summary == {"book": "test-book", "chapters": 3, "chapters_with_key_lessons": 2,
                       "skipped": ["Acknowledgments", "Index"]}
    root = out_dir(data_dir)
    assert sorted(p.name for p in (root / "chapters").iterdir()) == ["01.txt", "02.txt", "03.txt"]
    assert sorted(p.name for p in (root / "key_lessons").iterdir()) == ["02.txt", "03.txt"]


def test_chapter_file_has_one_block_per_line_and_no_key_lessons(epub_path, data_dir):
    standard_book(epub_path, key_lessons="b")
    split(epub_path, data_dir)
    lines = (out_dir(data_dir) / "chapters" / "02.txt").read_text(encoding="utf-8").splitlines()
    assert lines[0] == "CHAPTER 2" and lines[1] == "The Second Idea"
    assert "KEY LESSONS" not in lines
    assert (out_dir(data_dir) / "chapters" / "02.txt").read_text().endswith("\n")


def test_key_lessons_file_starts_with_the_heading(epub_path, data_dir):
    standard_book(epub_path, key_lessons="h2")
    split(epub_path, data_dir)
    lines = (out_dir(data_dir) / "key_lessons" / "03.txt").read_text(encoding="utf-8").splitlines()
    assert lines == ["Key Lessons", "Lesson one. Lesson two."]


def test_book_json_fields(epub_path, data_dir):
    standard_book(epub_path, key_lessons="b")
    split(epub_path, data_dir)
    data = manifest(data_dir)
    assert set(data) == {"schema_version", "slug", "title", "author", "source_file", "source_sha256",
                         "chapters", "skipped_sections", "checks"}
    assert data["schema_version"] == 1
    assert (data["slug"], data["title"], data["author"]) == ("test-book", "Test Book", "Ann Author")
    assert data["source_file"] == "book.epub"                      # base name only, no directory
    assert data["source_sha256"] == storage.sha256_file(epub_path)
    assert data["chapters"][0] == {"number": 1, "title": "CHAPTER 1 The First Idea", "subtitle": None,
                                   "text_file": "chapters/01.txt", "key_lessons_file": None,
                                   "word_count": data["chapters"][0]["word_count"]}
    assert data["chapters"][1]["key_lessons_file"] == "key_lessons/02.txt"
    assert data["chapters"][0]["word_count"] >= 400
    assert data["skipped_sections"] == [{"title": "Acknowledgments", "reason": "front or back matter"},
                                        {"title": "Index", "reason": "front or back matter"}]
    assert [c["name"] for c in data["checks"]] == [
        "toc_targets_exist", "toc_in_reading_order", "at_least_one_chapter",
        "chapter_min_words", "chapter_title_at_start"]
    assert all(c["passed"] for c in data["checks"])


def test_word_count_matches_chapter_file(epub_path, data_dir):
    standard_book(epub_path, key_lessons="b")
    split(epub_path, data_dir)
    for record in manifest(data_dir)["chapters"]:
        text = (out_dir(data_dir) / record["text_file"]).read_text(encoding="utf-8")
        assert record["word_count"] == len(text.split())


def test_subtitle_is_written_to_book_json(epub_path, data_dir):
    body = chapter_body(1, "One") + chapter_body(2, "Two")
    build_epub(epub_path, documents={"d.xhtml": xhtml(body)},
               toc=[Toc("CHAPTER 1 One", "d.xhtml#c1"), Toc("A subtitle", "d.xhtml#c1"),
                    Toc("CHAPTER 2 Two", "d.xhtml#c2")])
    split(epub_path, data_dir)
    assert [c["subtitle"] for c in manifest(data_dir)["chapters"]] == ["A subtitle", None]


def test_nav_based_book_splits(epub_path, data_dir):
    standard_book(epub_path, toc_kind="nav")
    assert split(epub_path, data_dir)["chapters"] == 3


def test_title_missing_uses_file_stem_for_slug_and_title(tmp_path, data_dir):
    path = tmp_path / "My Odd Book.epub"
    body = chapter_body(1, "One")
    build_epub(path, documents={"d.xhtml": xhtml(body)}, toc=[Toc("CHAPTER 1 One", "d.xhtml#c1")],
               title=None, author=None)
    assert split(path, data_dir)["book"] == "my-odd-book"
    data = manifest(data_dir, "my-odd-book")
    assert data["title"] == "My Odd Book" and data["author"] is None


def test_debug_log_records_files_written(epub_path, data_dir, caplog):
    standard_book(epub_path)
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        split(epub_path, data_dir)
    assert "wrote file" in caplog.text and "book.json" in caplog.text


# --- rerun and conflict ------------------------------------------------------------------

def test_rerun_on_same_file_overwrites_outputs(epub_path, data_dir):
    standard_book(epub_path)
    first = split(epub_path, data_dir)
    chapter_file = out_dir(data_dir) / "chapters" / "01.txt"
    chapter_file.write_text("tampered")
    second = split(epub_path, data_dir)
    assert first == second
    assert chapter_file.read_text() != "tampered"


def test_rerun_removes_stale_files(epub_path, data_dir):
    standard_book(epub_path)
    split(epub_path, data_dir)
    stale_chapter = out_dir(data_dir) / "chapters" / "09.txt"
    stale_lessons = out_dir(data_dir) / "key_lessons" / "01.txt"
    stale_lessons.parent.mkdir(exist_ok=True)
    stale_chapter.write_text("old")
    stale_lessons.write_text("old")
    split(epub_path, data_dir)
    assert not stale_chapter.exists() and not stale_lessons.exists()


def test_different_book_with_same_slug_is_refused_and_left_untouched(tmp_path, data_dir):
    first, second = tmp_path / "one.epub", tmp_path / "two.epub"
    standard_book(first)
    build_epub(second, documents={"d.xhtml": xhtml(chapter_body(1, "Other"))},
               toc=[Toc("CHAPTER 1 Other", "d.xhtml#c1")])     # same title "Test Book", other content
    split(first, data_dir)
    before = (out_dir(data_dir) / "book.json").read_bytes()
    with pytest.raises(BookError) as error:
        split(second, data_dir)
    assert str(error.value) == "A different book with the same title is already split: test-book."
    assert (out_dir(data_dir) / "book.json").read_bytes() == before


def test_damaged_existing_book_json_is_reported(epub_path, data_dir):
    standard_book(epub_path)
    split(epub_path, data_dir)
    (out_dir(data_dir) / "book.json").write_text("{broken")
    with pytest.raises(BookError, match="damaged"):
        split(epub_path, data_dir)


def test_no_temp_files_are_left_behind(epub_path, data_dir):
    standard_book(epub_path, key_lessons="b")
    split(epub_path, data_dir)
    leftovers = [p for p in data_dir.rglob("*") if p.name.endswith(".tmp")]
    assert leftovers == []


# --- failures: nothing is written -----------------------------------------------------------

def assert_nothing_written(data_dir):
    assert not (data_dir / "books").exists()


def test_unsupported_book_type_is_refused(tmp_path, data_dir):
    book = tmp_path / "b.mobi"
    book.write_bytes(b"x")
    with pytest.raises(BookError) as error:
        split(book, data_dir)
    assert str(error.value) == "Unsupported book file type '.mobi'. Use an EPUB or a PDF."
    assert_nothing_written(data_dir)


def test_missing_anchor_fails_the_targets_check(epub_path, data_dir):
    body = chapter_body(1, "One") + chapter_body(2, "Two")
    build_epub(epub_path, documents={"d.xhtml": xhtml(body)},
               toc=[Toc("CHAPTER 1 One", "d.xhtml#c1"), Toc("CHAPTER 2 Two", "d.xhtml#nope")])
    with pytest.raises(BookError) as error:
        split(epub_path, data_dir)
    assert "toc_targets_exist" in str(error.value) and "CHAPTER 2 Two" in str(error.value)
    assert_nothing_written(data_dir)


def test_toc_file_outside_reading_order_fails_the_targets_check(epub_path, data_dir):
    build_epub(epub_path, documents={"d.xhtml": xhtml(chapter_body(1, "One"))},
               toc=[Toc("CHAPTER 1 One", "d.xhtml#c1"), Toc("Ghost", "ghost.xhtml")])
    with pytest.raises(BookError, match="toc_targets_exist"):
        split(epub_path, data_dir)


def test_out_of_order_toc_fails_the_order_check(epub_path, data_dir):
    body = chapter_body(1, "One") + chapter_body(2, "Two")
    build_epub(epub_path, documents={"d.xhtml": xhtml(body)},
               toc=[Toc("CHAPTER 2 Two", "d.xhtml#c2"), Toc("CHAPTER 1 One", "d.xhtml#c1")])
    with pytest.raises(BookError, match="toc_in_reading_order"):
        split(epub_path, data_dir)
    assert_nothing_written(data_dir)


def test_short_chapter_fails_and_names_the_chapter(epub_path, data_dir):
    body = chapter_body(1, "One") + chapter_body(2, "Two", filler=50)
    build_epub(epub_path, documents={"d.xhtml": xhtml(body)},
               toc=[Toc("CHAPTER 1 One", "d.xhtml#c1"), Toc("CHAPTER 2 Two", "d.xhtml#c2")])
    with pytest.raises(BookError) as error:
        split(epub_path, data_dir)
    assert "chapter_min_words" in str(error.value) and "chapter 2 (CHAPTER 2 Two)" in str(error.value)
    assert_nothing_written(data_dir)


def test_toc_pointing_to_wrong_place_fails_title_check(epub_path, data_dir):
    # Chapter 2's TOC entry points into the middle of chapter 1, so its text does not start with its title.
    body = (chapter_body(1, "One") + f'<p id="mid">{words(400, "mid")}</p>' + chapter_body(2, "Two"))
    build_epub(epub_path, documents={"d.xhtml": xhtml(body)},
               toc=[Toc("CHAPTER 1 One", "d.xhtml#c1"), Toc("CHAPTER 2 Two", "d.xhtml#mid")])
    with pytest.raises(BookError) as error:
        split(epub_path, data_dir)
    assert "chapter_title_at_start" in str(error.value) and "chapter 2 (CHAPTER 2 Two)" in str(error.value)
    assert_nothing_written(data_dir)


def test_book_with_only_back_matter_fails_the_chapter_check(epub_path, data_dir):
    build_epub(epub_path, documents={"d.xhtml": xhtml('<p id="a">Thanks</p>')},
               toc=[Toc("Acknowledgments", "d.xhtml#a")])
    with pytest.raises(BookError, match="at_least_one_chapter"):
        split(epub_path, data_dir)


def test_not_a_zip_is_reported_as_book_error(epub_path, data_dir):
    epub_path.write_text("junk")
    with pytest.raises(BookError):
        split(epub_path, data_dir)


def test_failed_checks_are_all_logged_before_raising(epub_path, data_dir, caplog):
    build_epub(epub_path, documents={"d.xhtml": xhtml('<p id="a">Thanks</p>')},
               toc=[Toc("Acknowledgments", "d.xhtml#a")])
    with caplog.at_level(logging.DEBUG, logger="bookpractice"), pytest.raises(BookError):
        split(epub_path, data_dir)
    for name in ("toc_targets_exist", "toc_in_reading_order", "at_least_one_chapter",
                 "chapter_min_words", "chapter_title_at_start"):
        assert f"check {name}" in caplog.text


def test_error_messages_end_with_a_period(epub_path, data_dir):
    body = chapter_body(1, "One", filler=10)
    build_epub(epub_path, documents={"d.xhtml": xhtml(body)}, toc=[Toc("CHAPTER 1 One", "d.xhtml#c1")])
    with pytest.raises(BookError) as error:
        split(epub_path, data_dir)
    assert str(error.value).endswith(".")


def test_file_names_come_only_from_config(epub_path, data_dir, monkeypatch):
    """Changing the name pattern and suffix in config changes every path, with no .txt left over."""
    monkeypatch.setattr(config, "TEXT_FILE_NAME_FORMAT", "{number:03d}.md")
    monkeypatch.setattr(config, "TEXT_FILE_SUFFIX", ".md")
    standard_book(epub_path, key_lessons="b")
    split(epub_path, data_dir)
    root = out_dir(data_dir)
    assert sorted(p.name for p in (root / "chapters").iterdir()) == ["001.md", "002.md", "003.md"]
    assert sorted(p.name for p in (root / "key_lessons").iterdir()) == ["002.md", "003.md"]
    records = manifest(data_dir)["chapters"]
    assert records[1]["text_file"] == "chapters/002.md" and records[1]["key_lessons_file"] == "key_lessons/002.md"
    # Stale files are recognised by the same suffix.
    stale = root / "chapters" / "009.md"
    stale.write_text("old")
    split(epub_path, data_dir)
    assert not stale.exists()
