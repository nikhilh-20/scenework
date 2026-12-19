import logging

import pytest
from lxml import etree

from bookpractice import config, epub_reader, sections
from bookpractice.epub_reader import Block, Book, TocEntry
from bookpractice.sections import Chapter, ResolvedEntry, Section
from tests.epub_factory import Toc, build_epub, chapter_body, standard_book, words, xhtml


def make_book(blocks, toc, anchors=None, doc_starts=None):
    return Book("T", "A", ["d"], [Block(t, h) for t, h in blocks], anchors or {}, doc_starts or {"d": 0},
                [TocEntry(*entry) for entry in toc])


def pos(title, position):
    return ResolvedEntry(TocEntry(title, "d", None), position, None)


# --- normalize_text ---------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("CHAPTER 1 | THE NEW RULES", "chapter 1 the new rules"),
    ("BEWARE “YES”—MASTER “NO” ", "beware yesmaster no"),
    ("Don’t  Feel", "dont feel"),
    ("  Key\u00a0Lessons\n", "key lessons"),
    ("!!!", ""),
    ("Café 2", "café 2"),
])
def test_normalize_text(raw, expected):
    assert sections.normalize_text(raw) == expected


# --- resolve_toc -----------------------------------------------------------------------

def test_entry_with_anchor_resolves_to_anchor_position():
    book = make_book([("a", False)] * 4, [("T", "d", "x")], anchors={("d", "x"): 2})
    assert [(r.position, r.problem) for r in sections.resolve_toc(book)] == [(2, None)]


def test_entry_without_anchor_resolves_to_first_block_of_file():
    book = make_book([("a", False)] * 4, [("T", "d", None)], doc_starts={"d": 3})
    assert sections.resolve_toc(book)[0].position == 3


def test_entry_pointing_to_file_outside_spine_has_problem():
    book = make_book([("a", False)], [("T", "other.xhtml", None)])
    result = sections.resolve_toc(book)[0]
    assert result.position is None
    assert "not in the book's reading order" in result.problem


def test_entry_with_missing_anchor_has_problem():
    book = make_book([("a", False)], [("T", "d", "ghost")])
    result = sections.resolve_toc(book)[0]
    assert result.position is None
    assert "#ghost" in result.problem


def test_every_toc_entry_and_position_is_logged(caplog):
    book = make_book([("a", False)], [("Title One", "d", None)])
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        sections.resolve_toc(book)
    assert "TOC entry 'Title One'" in caplog.text and "position 0" in caplog.text


# --- build_sections -----------------------------------------------------------------------

def test_sections_span_to_next_position_and_last_to_end():
    book = make_book([("b", False)] * 10, [])
    result = sections.build_sections(book, [pos("A", 2), pos("B", 5)])
    assert result == [Section("A", None, 2, 5), Section("B", None, 5, 10)]


def test_blocks_before_first_section_are_dropped_and_counted(caplog):
    book = make_book([("b", False)] * 10, [])
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        result = sections.build_sections(book, [pos("A", 3)])
    assert result[0].start == 3
    assert "3 blocks before the first section are dropped" in caplog.text


def test_equal_positions_merge_into_title_and_subtitle():
    book = make_book([("b", False)] * 10, [])
    result = sections.build_sections(book, [pos("T", 0), pos("Sub1", 0), pos("Sub2", 0), pos("Next", 4)])
    assert result == [Section("T", "Sub1 | Sub2", 0, 4), Section("Next", None, 4, 10)]


def test_single_extra_entry_becomes_subtitle():
    book = make_book([("b", False)] * 3, [])
    assert sections.build_sections(book, [pos("T", 0), pos("S", 0)])[0].subtitle == "S"


def test_unresolved_entries_are_left_out():
    book = make_book([("b", False)] * 6, [])
    unresolved = ResolvedEntry(TocEntry("Bad", "d", "x"), None, "problem")
    result = sections.build_sections(book, [pos("A", 0), unresolved, pos("B", 3)])
    assert [s.title for s in result] == ["A", "B"]


def test_no_located_entries_gives_no_sections(caplog):
    book = make_book([("b", False)] * 6, [])
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        assert sections.build_sections(book, []) == []
    assert "6 blocks before the first section are dropped" in caplog.text


def test_out_of_order_positions_never_make_a_negative_span():
    book = make_book([("b", False)] * 10, [])
    result = sections.build_sections(book, [pos("A", 6), pos("B", 2)])
    assert result[0] == Section("A", None, 6, 6)
    assert result[1] == Section("B", None, 2, 10)


# --- skipped titles ------------------------------------------------------------------------

@pytest.mark.parametrize("title", [
    "Cover", "Title Page", "Dedication", "Contents", "Table of Contents", "Acknowledgments",
    "Acknowledgements", "Notes", "Endnotes", "INDEX", "Credits", "Copyright", "Bibliography",
    "References", "Also By", "About the Author", "About the Authors", "About the Publisher",
    "  index ", "Table  of   Contents", "Notes!",
])
def test_front_and_back_matter_titles_are_skipped(title):
    assert sections.is_skipped_title(title)


@pytest.mark.parametrize("title", [
    "About the Author's Method", "About the Book", "Praise for This Book", "Praise for the Authors",
    "Also by the Same Author", "About the Publisher and Printer",
])
def test_prefixed_titles_are_skipped(title):
    assert sections.is_skipped_title(title)


@pytest.mark.parametrize("title", [
    "CHAPTER 1 | THE NEW RULES", "Appendix: Prepare a Negotiation One Sheet", "Notes on Method",
    "Introduction", "Indexing Your Thoughts", "About Time", "Aboutthe",
])
def test_chapter_titles_are_not_skipped(title):
    assert not sections.is_skipped_title(title)


# --- split_key_lessons ----------------------------------------------------------------------

def blocks(*items):
    return [Block(text, heading) for text, heading in items]


def test_bold_key_lessons_heading_splits():
    chapter = blocks(("Intro", False), ("More", False), ("KEY LESSONS", True), ("Lesson", False))
    text, lessons = sections.split_key_lessons(chapter)
    assert [b.text for b in text] == ["Intro", "More"]
    assert [b.text for b in lessons] == ["KEY LESSONS", "Lesson"]


def test_h2_key_lessons_heading_splits():
    # Built through the reader so the heading comes from a real <h2>.
    root = etree.fromstring(xhtml("<p>Intro</p><h2>Key Lessons</h2><p>Lesson</p>").encode())
    root_blocks = epub_reader.extract_document(root).blocks
    text, lessons = sections.split_key_lessons(root_blocks)
    assert [b.text for b in text] == ["Intro"] and lessons[0].text == "Key Lessons"


@pytest.mark.parametrize("heading", ["Key Lessons", "KEY TAKEAWAYS", "Key Points", "Chapter Summary", "Summary",
                                     "Key  Lessons:", "key lessons"])
def test_every_heading_variant_splits(heading):
    text, lessons = sections.split_key_lessons(blocks(("Intro", False), (heading, True), ("x", False)))
    assert len(text) == 1 and len(lessons) == 2


def test_bold_block_that_is_not_a_key_lessons_heading_is_ignored():
    chapter = blocks(("Intro", False), ("A BOLD SUBHEAD", True), ("Body", False))
    text, lessons = sections.split_key_lessons(chapter)
    assert text == chapter and lessons == []


def test_plain_paragraph_saying_key_lessons_is_ignored():
    chapter = blocks(("Intro", False), ("Key lessons", False), ("Body", False))
    text, lessons = sections.split_key_lessons(chapter)
    assert text == chapter and lessons == []


def test_sentence_containing_key_lessons_in_heading_is_ignored():
    chapter = blocks(("Intro", False), ("The Key Lessons of Chapter One", True), ("Body", False))
    assert sections.split_key_lessons(chapter)[1] == []


def test_only_first_key_lessons_heading_splits():
    chapter = blocks(("Intro", False), ("KEY LESSONS", True), ("a", False), ("KEY LESSONS", True), ("b", False))
    text, lessons = sections.split_key_lessons(chapter)
    assert len(text) == 1 and len(lessons) == 4


def test_key_lessons_heading_as_first_block_leaves_empty_text():
    text, lessons = sections.split_key_lessons(blocks(("KEY LESSONS", True), ("a", False)))
    assert text == [] and len(lessons) == 2


def test_chapter_without_key_lessons():
    chapter = blocks(("Intro", False))
    assert sections.split_key_lessons(chapter) == (chapter, [])


def test_empty_chapter():
    assert sections.split_key_lessons([]) == ([], [])


# --- build_chapters ------------------------------------------------------------------------------

def test_chapters_are_numbered_in_order_and_skipped_are_recorded():
    book = make_book([(f"b{i}", False) for i in range(8)], [])
    secs = [Section("Dedication", None, 0, 1), Section("One", "Sub", 1, 4), Section("Two", None, 4, 6),
            Section("Index", None, 6, 8)]
    chapters, skipped = sections.build_chapters(book, secs)
    assert [(c.number, c.title, c.subtitle) for c in chapters] == [(1, "One", "Sub"), (2, "Two", None)]
    assert [(s.title, s.reason) for s in skipped] == [("Dedication", "front or back matter"),
                                                       ("Index", "front or back matter")]
    assert [b.text for b in chapters[0].text_blocks] == ["b1", "b2", "b3"]


def test_chapter_gets_key_lessons_split_and_word_count_excludes_them(caplog):
    book = make_book([("one two three", False), ("KEY LESSONS", True), ("four five", False)], [])
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        chapters, _ = sections.build_chapters(book, [Section("One", None, 0, 3)])
    assert chapters[0].word_count == 3
    assert [b.text for b in chapters[0].key_lesson_blocks] == ["KEY LESSONS", "four five"]
    assert "key lessons start at chapter block 1 of 3" in caplog.text


def test_skipped_section_is_not_key_lesson_split():
    book = make_book([("Notes", False), ("KEY LESSONS", True)], [])
    chapters, skipped = sections.build_chapters(book, [Section("Notes", None, 0, 2)])
    assert chapters == [] and len(skipped) == 1


def test_no_sections_gives_no_chapters():
    assert sections.build_chapters(make_book([], []), []) == ([], [])


def test_skipped_section_is_logged(caplog):
    book = make_book([("x", False)], [])
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        sections.build_chapters(book, [Section("Index", None, 0, 1)])
    assert "skipped section 'Index'" in caplog.text


# --- end to end through the reader -------------------------------------------------------------------

def test_standard_book_with_bold_key_lessons(epub_path):
    standard_book(epub_path, key_lessons="b")
    book = epub_reader.read_book(epub_path)
    chapters, skipped = sections.build_chapters(book, sections.build_sections(book, sections.resolve_toc(book)))
    assert [bool(c.key_lesson_blocks) for c in chapters] == [False, True, True]
    assert [s.title for s in skipped] == ["Acknowledgments", "Index"]
    assert chapters[0].text_blocks[0].text == "CHAPTER 1"


def test_standard_book_with_h2_key_lessons(epub_path):
    standard_book(epub_path, key_lessons="h2")
    book = epub_reader.read_book(epub_path)
    chapters, _ = sections.build_chapters(book, sections.build_sections(book, sections.resolve_toc(book)))
    assert [bool(c.key_lesson_blocks) for c in chapters] == [False, True, True]
    assert chapters[1].key_lesson_blocks[0].text == "Key Lessons"


def test_duplicate_toc_targets_merge_into_title_and_subtitle(epub_path):
    body = chapter_body(1, "One", anchor="a") + chapter_body(2, "Two", anchor="a")
    build_epub(epub_path, documents={"d.xhtml": xhtml(body)},
               toc=[Toc("CHAPTER 1 One", "d.xhtml#c1"), Toc("How to begin", "d.xhtml#c1"),
                    Toc("CHAPTER 2 Two", "d.xhtml#c2")])
    book = epub_reader.read_book(epub_path)
    secs = sections.build_sections(book, sections.resolve_toc(book))
    assert [(s.title, s.subtitle) for s in secs] == [("CHAPTER 1 One", "How to begin"), ("CHAPTER 2 Two", None)]


def test_key_lessons_heading_wrapped_in_h2_and_div_splits_a_chapter():
    root = etree.fromstring(
        xhtml("<p>Intro</p><h2><div>Key Lessons</div></h2><p>Lesson</p>").encode())
    text, lessons = sections.split_key_lessons(epub_reader.extract_document(root).blocks)
    assert [b.text for b in text] == ["Intro"]
    assert [b.text for b in lessons] == ["Key Lessons", "Lesson"]
