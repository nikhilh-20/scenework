"""The splitter on PDF books made by tests/pdf_factory.py."""
import json

import pytest

from bookpractice import config, splitter
from bookpractice.errors import BookError
from tests.pdf_factory import MISSING_PAGE, Mark, chapter_page, filler, write_book_pdf


def split(path, data_dir):
    return splitter.split_book(path, data_dir)


def book_root(data_dir, slug="book"):
    return data_dir / "books" / slug


def manifest(data_dir, slug="book"):
    return json.loads((book_root(data_dir, slug) / "book.json").read_text(encoding="utf-8"))


def three_chapters(path, **kwargs):
    pages = [chapter_page(1, "First Idea"), chapter_page(2, "Second Idea"), chapter_page(3, "Third Idea")]
    outline = [Mark("1. First Idea", 1), Mark("2. Second Idea", 2), Mark("3. Third Idea", 3)]
    return write_book_pdf(path, pages, outline, **kwargs)


def test_a_pdf_book_is_split_into_chapter_files(tmp_path, data_dir):
    summary = split(three_chapters(tmp_path / "book.pdf"), data_dir)
    assert summary == {"book": "book", "chapters": 3, "chapters_with_key_lessons": 0, "skipped": []}
    files = sorted(p.name for p in (book_root(data_dir) / "chapters").iterdir())
    assert files == ["01.txt", "02.txt", "03.txt"]
    lines = (book_root(data_dir) / "chapters" / "02.txt").read_text(encoding="utf-8").splitlines()
    assert lines[0] == "2. Second Idea" and lines[1].startswith("c2w0 c2w1")
    assert len(lines) == 2


def test_book_json_of_a_pdf(tmp_path, data_dir):
    split(three_chapters(tmp_path / "book.pdf"), data_dir)
    data = manifest(data_dir)
    assert data["source_file"] == "book.pdf" and data["title"] == "book" and data["author"] is None
    assert [c["title"] for c in data["chapters"]] == ["1. First Idea", "2. Second Idea", "3. Third Idea"]
    assert [c["word_count"] for c in data["chapters"]] == [320 + 3] * 3     # filler words + the three words of the heading
    assert [check["name"] for check in data["checks"]] == [
        "toc_targets_exist", "toc_in_reading_order", "at_least_one_chapter", "chapter_min_words",
        "chapter_title_at_start"]
    assert all(check["passed"] for check in data["checks"])


def test_the_pdf_metadata_title_names_the_book(tmp_path, data_dir):
    split(three_chapters(tmp_path / "x.pdf", title="My Book", author="Ann Author"), data_dir)
    data = manifest(data_dir, "my-book")
    assert (data["title"], data["author"]) == ("My Book", "Ann Author")


def test_front_matter_bookmarks_are_skipped_and_parts_are_not_chapters(tmp_path, data_dir):
    pages = [["Acknowledgments", " ", "Thanks to all.", " "], chapter_page(1, "First Idea"),
             chapter_page(2, "Second Idea")]
    outline = [Mark("The Book", 1, [Mark("Acknowledgments", 1),
                                    Mark("Part One", 2, [Mark("1. First Idea", 2), Mark("2. Second Idea", 3)])])]
    summary = split(write_book_pdf(tmp_path / "book.pdf", pages, outline), data_dir)
    assert summary["chapters"] == 2 and summary["skipped"] == ["Acknowledgments"]


def test_a_key_lessons_section_is_split_off_a_pdf_chapter(tmp_path, data_dir):
    pages = [chapter_page(1, "First Idea") + ["Key Lessons", " ", "Lesson one is to listen first.", " "],
             chapter_page(2, "Second Idea")]
    outline = [Mark("1. First Idea", 1), Mark("2. Second Idea", 2)]
    summary = split(write_book_pdf(tmp_path / "book.pdf", pages, outline), data_dir)
    assert summary["chapters_with_key_lessons"] == 1
    lessons = (book_root(data_dir) / "key_lessons" / "01.txt").read_text(encoding="utf-8").splitlines()
    assert lessons == ["Key Lessons", "Lesson one is to listen first."]
    assert "Key Lessons" not in (book_root(data_dir) / "chapters" / "01.txt").read_text(encoding="utf-8")


def test_a_label_bookmark_followed_by_its_first_heading_becomes_one_chapter_with_a_subtitle(tmp_path, data_dir):
    pages = [chapter_page(1, "First Idea"),
             ["A Word on Method", " ", "Opening Question", " "] + filler(320, prefix="q") + [" "]]
    outline = [Mark("1. First Idea", 1), Mark("A Word on Method", 2), Mark("Opening Question", 2)]
    split(write_book_pdf(tmp_path / "book.pdf", pages, outline), data_dir)
    chapters = manifest(data_dir)["chapters"]
    assert [(c["title"], c["subtitle"]) for c in chapters] == [
        ("1. First Idea", None), ("A Word on Method", "Opening Question")]


def test_a_bookmark_outside_the_pages_fails_the_targets_check_and_writes_nothing(tmp_path, data_dir):
    pages = [chapter_page(1, "First Idea")]
    path = write_book_pdf(tmp_path / "book.pdf", pages, [Mark("1. First Idea", 1), Mark("Lost", MISSING_PAGE)])
    with pytest.raises(BookError, match="Check 'toc_targets_exist' failed: .*Lost"):
        split(path, data_dir)
    assert not (data_dir / "books").exists()


def test_a_bookmark_that_points_a_page_before_its_heading_still_finds_the_heading(tmp_path, data_dir):
    # The second bookmark points to page 2, but the heading of chapter 2 is on page 3.
    pages = [chapter_page(1, "First Idea"), ["more of the first chapter", " "] + filler(320, prefix="m") + [" "],
             chapter_page(2, "Second Idea")]
    path = write_book_pdf(tmp_path / "book.pdf", pages, [Mark("1. First Idea", 1), Mark("2. Second Idea", 2)])
    assert split(path, data_dir)["chapters"] == 2
    chapter_one = (book_root(data_dir) / "chapters" / "01.txt").read_text(encoding="utf-8")
    assert "more of the first chapter" in chapter_one and "c2w0" not in chapter_one
    assert (book_root(data_dir) / "chapters" / "02.txt").read_text(encoding="utf-8").startswith("2. Second Idea\n")


def test_a_heading_that_is_nowhere_in_the_book_fails_the_title_check_and_writes_nothing(tmp_path, data_dir):
    pages = [chapter_page(1, "First Idea"), chapter_page(2, "Another Name")]
    path = write_book_pdf(tmp_path / "book.pdf", pages, [Mark("1. First Idea", 1), Mark("2. Second Idea", 2)])
    with pytest.raises(BookError, match="Check 'chapter_title_at_start' failed: chapter 2 .*does not start with its title"):
        split(path, data_dir)
    assert not (data_dir / "books").exists()


def test_a_short_chapter_fails_the_word_check(tmp_path, data_dir):
    pages = [chapter_page(1, "First Idea"), ["2. Second Idea", " ", "only a few words here"]]
    path = write_book_pdf(tmp_path / "book.pdf", pages, [Mark("1. First Idea", 1), Mark("2. Second Idea", 2)])
    with pytest.raises(BookError, match="Check 'chapter_min_words' failed: chapter 2"):
        split(path, data_dir)


def test_a_pdf_without_bookmarks_fails_with_the_plain_message(tmp_path, data_dir):
    path = write_book_pdf(tmp_path / "book.pdf", [chapter_page(1, "First Idea")])
    with pytest.raises(BookError) as error:
        split(path, data_dir)
    assert str(error.value) == config.PDF_NO_BOOKMARKS_MESSAGE
    assert not (data_dir / "books").exists()


def test_a_second_pdf_with_the_same_name_but_other_content_is_refused(tmp_path, data_dir):
    split(three_chapters(tmp_path / "book.pdf"), data_dir)
    other = tmp_path / "other"
    other.mkdir()
    pages = [chapter_page(1, "First Idea", count=330)]
    write_book_pdf(other / "book.pdf", pages, [Mark("1. First Idea", 1)])
    with pytest.raises(BookError, match="A different book with the same title is already split"):
        split(other / "book.pdf", data_dir)


def test_splitting_the_same_pdf_twice_is_allowed(tmp_path, data_dir):
    path = three_chapters(tmp_path / "book.pdf")
    assert split(path, data_dir) == split(path, data_dir)
