import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.errors import DependencyError

from bookpractice import config, pdf_reader
from bookpractice.errors import BookError
from tests.pdf_factory import MISSING_PAGE, Mark, chapter_page, write_book_pdf


def read(path):
    return pdf_reader.read_book(path)


def texts(book):
    return [block.text for block in book.blocks]


# --- page_lines --------------------------------------------------------------------------------------------------

def test_page_lines_drops_blank_lines_and_the_page_number_line():
    assert pdf_reader.page_lines(" \n 13\nfirst line \nsecond line ") == ["first line ", "second line "]


def test_page_lines_keeps_a_first_line_that_is_not_only_a_number():
    assert pdf_reader.page_lines("13 apples\nmore") == ["13 apples", "more"]
    assert pdf_reader.page_lines("Chapter 13\nmore") == ["Chapter 13", "more"]


def test_page_lines_drops_only_the_first_number_line():
    assert pdf_reader.page_lines("7\n1990\ntext") == ["1990", "text"]


def test_page_lines_also_drops_the_blank_lines_right_after_the_page_number():
    assert pdf_reader.page_lines(" \n 13\n \n  \nfirst line\n \nnext") == ["first line", " ", "next"]


def test_blank_lines_after_a_line_that_is_not_a_page_number_are_kept():
    assert pdf_reader.page_lines("text\n \nmore") == ["text", " ", "more"]


def test_a_paragraph_that_continues_after_a_page_number_and_blank_lines_is_not_split(tmp_path):
    pages = [["1. One", " ", "a sentence that goes on over"], ["more of it.", " ", "Next paragraph.", " "]]
    book = read(write_book_pdf(tmp_path / "b.pdf", pages, [Mark("1. One", 1)], blank_after_number=True))
    assert texts(book) == ["1. One", "a sentence that goes on over more of it.", "Next paragraph."]


def test_page_lines_of_a_page_with_only_a_number_or_nothing():
    assert pdf_reader.page_lines(" \n 5\n") == []
    assert pdf_reader.page_lines("") == []
    assert pdf_reader.page_lines(" \n \n") == []


def test_page_lines_a_final_newline_ends_the_last_line_and_adds_no_line():
    assert pdf_reader.page_lines("3\ntext\n") == ["text"]
    assert pdf_reader.page_lines("3\ntext\n \n") == ["text", " "]
    assert pdf_reader.page_lines("3\ntext\n\n") == ["text", ""]


def test_page_lines_does_not_split_on_other_line_separators():
    assert pdf_reader.page_lines("3\nA\x0cB\u2028C") == ["A\x0cB\u2028C"]


# --- group_paragraphs --------------------------------------------------------------------------------------------

def test_blank_lines_of_any_kind_end_a_paragraph():
    tagged = [(0, "a"), (0, "b"), (0, ""), (0, "c"), (0, "   "), (0, "d"), (0, "\u00a0"), (0, "e")]
    assert pdf_reader.group_paragraphs(tagged) == [(0, ["a", "b"]), (0, ["c"]), (0, ["d"]), (0, ["e"])]


def test_a_paragraph_continues_over_a_page_end_that_has_no_blank_line():
    tagged = [(0, "a"), (0, "b"), (1, "c"), (1, ""), (1, "d")]
    assert pdf_reader.group_paragraphs(tagged) == [(0, ["a", "b", "c"]), (1, ["d"])]


def test_a_blank_line_at_a_page_end_or_start_keeps_paragraphs_apart():
    assert pdf_reader.group_paragraphs([(0, "a"), (0, " "), (1, "b")]) == [(0, ["a"]), (1, ["b"])]
    assert pdf_reader.group_paragraphs([(0, "a"), (1, " "), (1, "b")]) == [(0, ["a"]), (1, ["b"])]


def test_lines_are_stripped_and_blank_runs_make_no_empty_paragraph():
    assert pdf_reader.group_paragraphs([(0, " "), (0, "  a  "), (0, ""), (0, ""), (0, " ")]) == [(0, ["a"])]
    assert pdf_reader.group_paragraphs([]) == []


# --- join_lines --------------------------------------------------------------------------------------------------

def test_lines_are_joined_with_one_space():
    assert pdf_reader.join_lines(["one two", "three"]) == "one two three"
    assert pdf_reader.join_lines(["alone"]) == "alone"


def test_a_word_split_with_a_hyphen_is_joined_without_a_space_and_keeps_the_hyphen():
    assert pdf_reader.join_lines(["a multi-", "part word"]) == "a multi-part word"
    assert pdf_reader.join_lines(["agree-", "ment on", "agree-", "ments"]) == "agree-ment on agree-ments"


def test_a_hyphen_that_does_not_follow_a_letter_is_not_a_split_word():
    assert pdf_reader.join_lines(["in 1990-", "2000"]) == "in 1990- 2000"
    assert pdf_reader.join_lines(["wait -", "what"]) == "wait - what"
    assert pdf_reader.join_lines(["a dash \u2014", "here"]) == "a dash \u2014 here"


def test_the_joined_text_matches_the_text_with_the_line_break_removed():
    # The quote check looks the quote up in the chapter text, so the text must keep the hyphen.
    assert "multi-part" in pdf_reader.join_lines(["a multi-", "part"])


def test_spaces_inside_a_line_are_collapsed():
    assert pdf_reader.join_lines(["Open   the", "door  "]) == "Open the door"


# --- squash ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("a, b", [
    ("1.Don't Wait For Answers", "1. Don\u2019t Wait for ANSWERS"),
    ("2. Split the tasks", "2. Split the TASKS"),
])
def test_squash_ignores_case_spaces_and_punctuation(a, b):
    assert pdf_reader.squash(a) == pdf_reader.squash(b)


def test_squash_matches_a_ligature_with_the_letters_it_stands_for():
    assert pdf_reader.squash("\ufb01nd the o\ufb03ce") == pdf_reader.squash("find the office") == "findtheoffice"


def test_squash_keeps_letters_and_digits_only():
    assert pdf_reader.squash(' "Quoted" Heading 2! ') == "quotedheading2"
    assert pdf_reader.squash("... --") == ""


# --- flatten_leaves ----------------------------------------------------------------------------------------------

def test_leaves_skip_bookmarks_that_have_children():
    outline = ["Book", ["Preface", "Part I", ["Ch1"], "Part II", ["Ch2", "Ch3"], "Conclusion"]]
    assert pdf_reader.flatten_leaves(outline) == ["Preface", "Ch1", "Ch2", "Ch3", "Conclusion"]


def test_a_flat_outline_keeps_every_bookmark():
    assert pdf_reader.flatten_leaves(["A", "B", "C"]) == ["A", "B", "C"]


def test_a_bookmark_followed_by_an_empty_child_list_is_a_leaf():
    assert pdf_reader.flatten_leaves(["A", [], "B"]) == ["A", "B"]


def test_an_empty_outline_has_no_leaves():
    assert pdf_reader.flatten_leaves([]) == []


def test_deeply_nested_children_are_found():
    assert pdf_reader.flatten_leaves(["A", ["B", ["C", ["D"]]]]) == ["D"]


# --- pick_start --------------------------------------------------------------------------------------------------

def test_the_last_block_that_starts_with_the_title_wins():
    # A part's opening page lists the chapter titles first and repeats the first title as its heading.
    blocks = ["2splitthetasks3sharetheplan", "intro", "2splitthetasksbody", "text"]
    assert pdf_reader.pick_start(blocks, range(4), "2. Split the TASKS") == (2, "starts with the title")


def test_a_start_match_is_preferred_to_an_earlier_contains_match():
    blocks = ["see 3 share the plan here", "3sharetheplan", "other"]
    assert pdf_reader.pick_start(blocks, range(3), "3. Share the plan") == (1, "starts with the title")


def test_the_first_block_that_contains_the_title_is_used_when_none_starts_with_it():
    blocks = ["intro", "questionsaboutteamwork", "more teamwork"]
    assert pdf_reader.pick_start(blocks, range(3), "Teamwork") == (1, "contains the title")


def test_the_first_block_of_the_page_is_the_fallback():
    assert pdf_reader.pick_start(["aaa", "bbb"], range(2), "Missing title") == (0, "first block of the page")


def test_only_the_candidate_blocks_are_searched():
    blocks = ["title", "other", "title again"]
    assert pdf_reader.pick_start(blocks, range(1, 2), "Title") == (1, "first block of the page")


def test_a_title_without_letters_or_digits_uses_the_fallback():
    assert pdf_reader.pick_start(["abc", "def"], range(2), "...") == (0, "first block of the page")


# --- match_title and the search over pages ------------------------------------------------------------------

def test_match_title_gives_the_rule_and_none_when_nothing_matches():
    assert pdf_reader.match_title(["a", "title here"], range(2), "Title") == (1, "starts with the title")
    assert pdf_reader.match_title(["a", "see title"], range(2), "Title") == (1, "contains the title")
    assert pdf_reader.match_title(["a", "b"], range(2), "Title") is None
    assert pdf_reader.match_title(["a"], range(0), "Title") is None
    assert pdf_reader.match_title(["a"], range(1), "...") is None


def test_find_heading_takes_the_first_page_that_has_a_match():
    squashed = ["intro", "heading", "other", "heading"]
    pages = [0, 1, 2, 3]
    assert pdf_reader.find_heading(squashed, pages, "Heading", 0, 3) == (1, "starts with the title", 1)


def test_find_heading_prefers_a_start_match_on_an_earlier_page_to_a_start_match_on_a_later_page():
    assert pdf_reader.find_heading(["heading", "heading"], [0, 1], "Heading", 0, 1) == (0, "starts with the title", 0)


def test_find_heading_uses_both_rules_on_each_page_before_moving_on():
    # Page 0 only contains the title; page 1 starts with it. The first page with any match wins.
    squashed = ["see heading", "heading"]
    assert pdf_reader.find_heading(squashed, [0, 1], "Heading", 0, 1) == (0, "contains the title", 0)


def test_match_title_without_the_contains_rule_only_accepts_a_start_match():
    assert pdf_reader.match_title(["see title", "title here"], range(2), "Title", allow_contains=False) == (
        1, "starts with the title")
    assert pdf_reader.match_title(["see title"], range(1), "Title", allow_contains=False) is None


def test_find_heading_uses_the_contains_rule_only_on_the_bookmarks_own_page():
    squashed = ["a", "as a conclusion we see x", "conclusion"]
    assert pdf_reader.find_heading(squashed, [0, 1, 2], "Conclusion", 0, 2) == (2, "starts with the title", 2)
    assert pdf_reader.find_heading(["see conclusion", "x"], [0, 1], "Conclusion", 0, 1) == (0, "contains the title", 0)
    assert pdf_reader.find_heading(["x", "as a conclusion we see x"], [0, 1], "Conclusion", 0, 1) is None


def test_find_heading_stops_at_the_last_page():
    assert pdf_reader.find_heading(["a", "b", "heading"], [0, 1, 2], "Heading", 0, 1) is None
    assert pdf_reader.find_heading(["a", "b", "heading"], [0, 1, 2], "Heading", 0, 2) == (2, "starts with the title", 2)


def test_find_heading_skips_pages_with_no_paragraph_starting_on_them():
    assert pdf_reader.find_heading(["a", "heading"], [0, 3], "Heading", 0, 3) == (1, "starts with the title", 3)


def test_search_limit_is_the_page_of_the_next_bookmark():
    assert pdf_reader.search_limit([2, 5, 9], 0, 20) == 5
    assert pdf_reader.search_limit([2, 5, 9], 1, 20) == 9


def test_search_limit_of_the_last_bookmark_is_the_last_page():
    assert pdf_reader.search_limit([2, 5, 9], 2, 20) == 19


def test_search_limit_skips_bookmarks_outside_the_book():
    assert pdf_reader.search_limit([2, None, 50, 7], 0, 20) == 7
    assert pdf_reader.search_limit([2, None, -1], 0, 20) == 19


def test_search_limit_is_never_before_the_bookmarks_own_page():
    assert pdf_reader.search_limit([5, 3], 0, 20) == 5
    assert pdf_reader.search_limit([4, 4], 0, 20) == 4


# --- merge_label_bookmarks -------------------------------------------------------------------------------------

def test_a_label_bookmark_shares_its_start_with_the_next_bookmark():
    squashed = ["intro", "aboutthebook", "questions", "body"]
    assert pdf_reader.merge_label_bookmarks(["About the Book", "Questions"], [1, 2], squashed) == [1, 1]


def test_a_row_of_labels_passes_the_first_start_down():
    squashed = ["x", "labela", "labelb", "headingc", "body"]
    assert pdf_reader.merge_label_bookmarks(["Label A", "Label B", "Heading C"], [1, 2, 3], squashed) == [1, 1, 1]


def test_a_bookmark_whose_block_has_more_than_the_title_is_not_a_label():
    squashed = ["aboutthebook plus a long first paragraph", "next"]
    assert pdf_reader.merge_label_bookmarks(["About the Book", "Next"], [0, 1], squashed) == [0, 1]


def test_a_bookmark_is_not_a_label_when_the_next_one_is_further_away():
    assert pdf_reader.merge_label_bookmarks(["A", "B"], [0, 2], ["a", "x", "b"]) == [0, 2]


def test_a_bookmark_that_points_to_the_same_block_is_left_alone():
    assert pdf_reader.merge_label_bookmarks(["A", "B"], [0, 0], ["a"]) == [0, 0]


def test_bookmarks_without_a_position_are_left_alone():
    assert pdf_reader.merge_label_bookmarks(["A", "B", "C"], [None, 1, None], ["x", "b"]) == [None, 1, None]
    assert pdf_reader.merge_label_bookmarks(["A", "B"], [0, None], ["a"]) == [0, None]


def test_a_label_at_the_end_of_the_book_does_not_fail():
    assert pdf_reader.merge_label_bookmarks(["A", "B"], [1, 2], ["x"]) == [1, 2]
    assert pdf_reader.merge_label_bookmarks(["A"], [0], ["a"]) == [0]


def test_an_empty_title_is_never_a_label():
    assert pdf_reader.merge_label_bookmarks(["...", "B"], [0, 1], ["", "b"]) == [0, 1]


# --- build_book (plain data) ---------------------------------------------------------------------------------

DOC = config.PDF_DOCUMENT_NAME


def build(lines_by_page, bookmarks, **kwargs):
    tagged = [(page, line) for page, lines in enumerate(lines_by_page) for line in lines]
    return pdf_reader.build_book(kwargs.get("title"), kwargs.get("author"), len(lines_by_page), tagged, bookmarks)


def test_build_book_structure():
    book = build([["Intro", "", "text one", ""], ["Chapter Two", "", "text two"]], [("Intro", 0), ("Chapter Two", 1)])
    assert texts(book) == ["Intro", "text one", "Chapter Two", "text two"]
    assert book.spine == [DOC] and book.doc_starts == {DOC: 0}
    assert [(e.title, e.path, e.anchor) for e in book.toc] == [("Intro", DOC, "0"), ("Chapter Two", DOC, "1")]
    assert book.anchors == {(DOC, "0"): 0, (DOC, "1"): 2}
    assert [b.is_heading for b in book.blocks] == [True, False, True, False]


def test_a_paragraph_over_a_page_end_is_one_block_that_belongs_to_the_page_where_it_starts():
    book = build([["first", "second half"], ["of it", "", "Next Chapter", ""], ["body"]],
                 [("Next Chapter", 1)])
    assert texts(book) == ["first second half of it", "Next Chapter", "body"]
    assert book.anchors == {(DOC, "0"): 1}


def test_a_page_where_no_paragraph_starts_points_to_the_next_paragraph():
    # Page 1 only continues the paragraph that began on page 0, so the bookmark points past it.
    book = build([["start of a long"], ["paragraph"], ["", "New Chapter"]], [("New Chapter", 1)])
    assert texts(book) == ["start of a long paragraph", "New Chapter"]
    assert book.anchors == {(DOC, "0"): 1}


def test_a_bookmark_on_the_last_page_with_no_paragraph_starting_there_points_to_the_end():
    book = build([["only paragraph"], ["continued"]], [("Gone", 1)])
    assert book.anchors == {(DOC, "0"): 1}      # len(blocks), which the splitter treats as the end


def test_a_bookmark_outside_the_pages_gets_no_anchor_but_keeps_its_entry():
    book = build([["a"], ["b"]], [("A", 0), ("Far", 7), ("Lost", None), ("Negative", -1)])
    assert [e.anchor for e in book.toc] == ["0", "1", "2", "3"]
    assert book.anchors == {(DOC, "0"): 0}


def test_the_chosen_start_blocks_and_key_lesson_headings_are_headings():
    book = build([["Ch One", "", "body", "", "KEY LESSONS", "", "lesson", "", "Summary: here"]], [("Ch One", 0)])
    assert [b.is_heading for b in book.blocks] == [True, False, True, False, False]
    assert book.blocks[2].text == "KEY LESSONS"


def test_the_label_bookmark_fix_gives_one_start_to_both_bookmarks():
    book = build([["About", "", "Questions Heading", "", "body words"]], [("About", 0), ("Questions Heading", 0)])
    assert book.anchors == {(DOC, "0"): 0, (DOC, "1"): 0}
    book = build([["Some intro", "", "About", "", "Questions Heading", "", "body"]],
                 [("About", 0), ("Questions Heading", 0)])
    assert book.anchors[(DOC, "0")] == book.anchors[(DOC, "1")] == 1


def test_a_book_with_no_text_has_no_blocks_and_anchors_at_zero():
    book = build([[], []], [("Start", 0)])
    assert book.blocks == [] and book.anchors == {(DOC, "0"): 0}


def test_title_and_author_are_passed_through():
    book = build([["a"]], [("a", 0)], title="T", author="A")
    assert (book.title, book.author) == ("T", "A")


def test_a_heading_on_a_later_page_than_its_bookmark_is_found():
    book = build([["First Chapter", "", "text", ""], ["more text", ""], ["Second Chapter", "", "body", ""],
                  ["Third Chapter", "", "body"]],
                 [("First Chapter", 0), ("Second Chapter", 1), ("Third Chapter", 3)])
    assert [book.blocks[book.anchors[(DOC, str(n))]].text for n in range(3)] == [
        "First Chapter", "Second Chapter", "Third Chapter"]
    assert book.blocks[book.anchors[(DOC, "1")]].is_heading


def test_the_search_for_a_heading_stops_at_the_page_of_the_next_bookmark():
    # "Second Chapter" is on page 2, but the next bookmark is on page 1, so page 2 is not searched.
    book = build([["First Chapter", "", "text", ""], ["Third Chapter", "", "more", ""], ["Second Chapter", "", "body"]],
                 [("First Chapter", 0), ("Second Chapter", 0), ("Third Chapter", 1)])
    assert book.anchors[(DOC, "1")] == book.anchors[(DOC, "0")] == 0      # fallback: first block of page 0


def test_the_search_may_run_to_the_last_page_of_the_book_for_the_last_bookmark():
    book = build([["Intro", ""], ["more", ""], ["Last Chapter", "", "body"]], [("Last Chapter", 0)])
    assert book.blocks[book.anchors[(DOC, "0")]].text == "Last Chapter"


def test_a_body_paragraph_on_a_later_page_that_only_mentions_the_title_is_not_a_chapter_start():
    book = build([["Page two intro", ""], ["As a conclusion, we see x.", ""], ["more", ""]], [("Conclusion", 0)])
    assert book.anchors == {(DOC, "0"): 0}      # fallback: first block of the bookmark's page


def test_a_title_on_the_bookmarks_own_page_inside_a_longer_heading_is_still_found():
    book = build([["Intro", "", "Questions About Teamwork", ""]], [("Teamwork", 0)])
    assert book.anchors == {(DOC, "0"): 1}


def test_a_heading_on_a_later_page_is_logged(caplog):
    import logging
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        build([["Intro", ""], ["Chapter Two", "", "body"]], [("Chapter Two", 0)])
    assert "points to page 1 but its heading is on page 2" in caplog.text


def test_the_first_block_of_the_bookmark_page_is_used_when_no_page_in_range_matches(caplog):
    import logging
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        book = build([["first words", "", "other"], ["more", ""]], [("Missing Title", 0)])
    assert book.anchors == {(DOC, "0"): 0}
    assert "no heading found on pages 1 to 2" in caplog.text


# --- real PDF files ----------------------------------------------------------------------------------------------

def normal_book(path, **kwargs):
    pages = [chapter_page(1, "First Idea"), chapter_page(2, "Second Idea"), chapter_page(3, "Third Idea")]
    outline = [Mark("1. First Idea", 1), Mark("2. Second Idea", 2), Mark("3. Third Idea", 3)]
    return write_book_pdf(path, pages, outline, **kwargs)


def test_a_normal_book_gives_blocks_toc_and_anchors(tmp_path):
    book = read(normal_book(tmp_path / "b.pdf", title="My Book", author="Ann Author"))
    assert (book.title, book.author) == ("My Book", "Ann Author")
    assert [e.title for e in book.toc] == ["1. First Idea", "2. Second Idea", "3. Third Idea"]
    assert book.spine == [DOC] and book.doc_starts == {DOC: 0}
    heading_positions = [book.anchors[(DOC, e.anchor)] for e in book.toc]
    assert [book.blocks[i].text for i in heading_positions] == ["1. First Idea", "2. Second Idea", "3. Third Idea"]
    assert heading_positions == [0, 2, 4]
    assert all(book.blocks[i].is_heading for i in heading_positions)
    assert len(book.blocks[1].text.split()) == 320 and book.blocks[1].text.startswith("c1w0 c1w1")


def test_the_page_number_lines_are_not_in_the_text(tmp_path):
    book = read(normal_book(tmp_path / "b.pdf"))
    assert not any(block.text.isdigit() for block in book.blocks)


def test_a_book_without_metadata_has_no_title_or_author(tmp_path):
    book = read(normal_book(tmp_path / "b.pdf"))
    assert (book.title, book.author) == (None, None)


def test_an_empty_or_blank_metadata_title_is_none(tmp_path):
    book = read(normal_book(tmp_path / "b.pdf", title="   ", author=""))
    assert (book.title, book.author) == (None, None)


def test_a_paragraph_that_runs_over_a_page_end_is_joined(tmp_path):
    pages = [["A. One", " ", "the first half of a sentence that ends on the next page, with a multi-"],
             ["part word and the rest.", " ", "Second paragraph."]]
    book = read(write_book_pdf(tmp_path / "b.pdf", pages, [Mark("A. One", 1)]))
    assert texts(book) == ["A. One", "the first half of a sentence that ends on the next page, with a multi-part "
                                     "word and the rest.", "Second paragraph."]


def test_nested_parts_give_only_leaf_chapters(tmp_path):
    pages = [["The Book", " "], ["Preface text", " "], ["Part I", " "], ["1. Alpha", " ", "alpha text", " "],
             ["Part II", " "], ["2. Beta", " ", "beta text", " "], ["Afterword", " ", "after text"]]
    outline = [Mark("The Book", 1, [Mark("Preface", 2),
                                     Mark("Part One", 3, [Mark("1. Alpha", 4)]),
                                     Mark("Part Two", 5, [Mark("2. Beta", 6)]),
                                     Mark("Afterword", 7)])]
    book = read(write_book_pdf(tmp_path / "b.pdf", pages, outline))
    assert [e.title for e in book.toc] == ["Preface", "1. Alpha", "2. Beta", "Afterword"]
    assert [book.blocks[book.anchors[(DOC, e.anchor)]].text for e in book.toc] == [
        "Preface text", "1. Alpha", "2. Beta", "Afterword"]


def test_a_part_opening_page_that_lists_its_chapters_starts_the_chapter_at_its_own_heading(tmp_path):
    pages = [["II", "Part Title", " ", "2. Alpha", "3. Beta", " ", " ", "2. Alpha", " ", "alpha body", " "],
             ["3. Beta", " ", "beta body"]]
    outline = [Mark("II Part Title", 1, [Mark("2. Alpha", 1), Mark("3. Beta", 2)])]
    book = read(write_book_pdf(tmp_path / "b.pdf", pages, outline))
    first = book.blocks[book.anchors[(DOC, book.toc[0].anchor)]]
    assert first.text == "2. Alpha" and book.blocks[book.anchors[(DOC, "0")] + 1].text == "alpha body"


def test_a_bookmark_that_points_outside_the_pages_has_no_anchor(tmp_path):
    pages = [chapter_page(1, "First Idea")]
    book = read(write_book_pdf(tmp_path / "b.pdf", pages, [Mark("1. First Idea", 1), Mark("Lost", MISSING_PAGE)]))
    assert [e.title for e in book.toc] == ["1. First Idea", "Lost"]
    assert (DOC, "1") not in book.anchors and (DOC, "0") in book.anchors


# --- files that cannot be read -----------------------------------------------------------------------------------

def test_a_pdf_without_bookmarks_is_refused(tmp_path):
    path = write_book_pdf(tmp_path / "b.pdf", [chapter_page(1, "First Idea")])
    with pytest.raises(BookError) as error:
        read(path)
    assert str(error.value) == ("This PDF has no bookmarks, so its chapters cannot be found. "
                                "Use an EPUB, or a PDF with bookmarks.")


def test_a_single_bookmark_without_children_is_a_leaf(tmp_path):
    path = write_book_pdf(tmp_path / "b.pdf", [["a"]], [Mark("Only", 1)])
    assert read(path).toc[0].title == "Only"      # a lone bookmark with no children is a leaf


def test_a_file_that_is_not_a_pdf_is_a_plain_error(tmp_path):
    path = tmp_path / "b.pdf"
    path.write_bytes(b"%PDF-1.4 this is cut off")
    with pytest.raises(BookError) as error:
        read(path)
    assert str(error.value) == config.PDF_UNREADABLE_MESSAGE


@pytest.mark.parametrize("content", [b"", b"just some text"])
def test_an_empty_or_text_file_is_a_plain_error(tmp_path, content):
    path = tmp_path / "b.pdf"
    path.write_bytes(content)
    with pytest.raises(BookError, match="could not be read"):
        read(path)


def test_a_password_protected_pdf_is_a_plain_error(tmp_path):
    plain = normal_book(tmp_path / "plain.pdf")
    writer = PdfWriter(clone_from=PdfReader(plain))
    writer.encrypt("secret")
    locked = tmp_path / "locked.pdf"
    with open(locked, "wb") as handle:
        writer.write(handle)
    with pytest.raises(BookError) as error:
        read(locked)
    assert str(error.value) == config.PDF_UNREADABLE_MESSAGE


def test_a_pdf_that_needs_the_cryptography_package_gets_its_own_message(tmp_path, monkeypatch):
    def needs_cryptography(_path):
        raise DependencyError("cryptography>=3.1 is required for AES algorithm")
    monkeypatch.setattr(pdf_reader, "PdfReader", needs_cryptography)
    with pytest.raises(BookError) as error:
        read(normal_book(tmp_path / "b.pdf"))
    assert str(error.value) == config.PDF_ENCRYPTED_MESSAGE


def test_a_file_over_the_size_limit_is_refused_before_it_is_opened(tmp_path, monkeypatch):
    path = normal_book(tmp_path / "b.pdf")
    monkeypatch.setattr(config, "MAX_BOOK_PDF_BYTES", path.stat().st_size - 1)
    monkeypatch.setattr(pdf_reader, "PdfReader", lambda _path: pytest.fail("the file was opened"))
    with pytest.raises(BookError, match="The PDF is larger than"):
        read(path)


def test_a_file_exactly_at_the_size_limit_is_read(tmp_path, monkeypatch):
    path = normal_book(tmp_path / "b.pdf")
    monkeypatch.setattr(config, "MAX_BOOK_PDF_BYTES", path.stat().st_size)
    assert read(path).toc


def test_a_pdf_with_too_many_pages_is_refused(tmp_path, monkeypatch):
    path = normal_book(tmp_path / "b.pdf")
    monkeypatch.setattr(config, "MAX_BOOK_PDF_PAGES", 2)
    with pytest.raises(BookError, match="more than 2 pages"):
        read(path)


def test_a_pdf_with_exactly_the_page_limit_is_read(tmp_path, monkeypatch):
    path = normal_book(tmp_path / "b.pdf")
    monkeypatch.setattr(config, "MAX_BOOK_PDF_PAGES", 3)
    assert len(read(path).toc) == 3


def test_a_missing_file_is_a_plain_error(tmp_path):
    with pytest.raises(BookError, match="could not be read"):
        read(tmp_path / "nothing.pdf")


def test_the_reader_logs_what_it_decides(tmp_path, caplog):
    import logging
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        read(normal_book(tmp_path / "b.pdf"))
    assert "PDF book built: 3 pages" in caplog.text and "-> block" in caplog.text
