import logging

from bookpractice import config, contents_check
from bookpractice.epub_reader import Block, TocEntry
from bookpractice.sections import Chapter, ResolvedEntry


def entry(title, position, problem=None):
    return ResolvedEntry(TocEntry(title, "d", None), position, problem)


def chapter(number, title, text, key_lessons=()):
    blocks = [Block(line, False) for line in text]
    return Chapter(number, title, None, blocks, [Block(k, False) for k in key_lessons])


def filler(count):
    return " ".join(f"w{i}" for i in range(count))


# --- toc_targets_exist ------------------------------------------------------------------

def test_targets_pass_when_all_resolved():
    result = contents_check.toc_targets_exist([entry("A", 0), entry("B", 3)])
    assert result["passed"] and result["name"] == "toc_targets_exist"


def test_targets_fail_names_the_entry_and_problem():
    result = contents_check.toc_targets_exist([entry("A", 0), entry("Bad One", None, "its anchor #x does not exist")])
    assert not result["passed"]
    assert "Bad One" in result["detail"] and "#x" in result["detail"]


def test_targets_pass_with_no_entries():
    assert contents_check.toc_targets_exist([])["passed"]


# --- toc_in_reading_order -------------------------------------------------------------------

def test_order_passes_for_increasing_and_equal_positions():
    assert contents_check.toc_in_reading_order([entry("A", 0), entry("B", 0), entry("C", 5)])["passed"]


def test_order_fails_when_a_position_decreases():
    result = contents_check.toc_in_reading_order([entry("A", 5), entry("B", 2)])
    assert not result["passed"]
    assert "'B' comes before 'A'" in result["detail"]


def test_order_ignores_unlocated_entries():
    items = [entry("A", 5), entry("Lost", None, "gone"), entry("C", 6)]
    assert contents_check.toc_in_reading_order(items)["passed"]


def test_order_compares_across_an_unlocated_entry():
    items = [entry("A", 5), entry("Lost", None, "gone"), entry("C", 1)]
    assert not contents_check.toc_in_reading_order(items)["passed"]


def test_order_passes_with_no_entries():
    assert contents_check.toc_in_reading_order([])["passed"]


# --- at_least_one_chapter ----------------------------------------------------------------------

def test_no_chapters_fails():
    result = contents_check.at_least_one_chapter([])
    assert not result["passed"] and result["name"] == "at_least_one_chapter"


def test_one_chapter_passes():
    assert contents_check.at_least_one_chapter([chapter(1, "A", ["x"])])["passed"]


# --- chapter_min_words ----------------------------------------------------------------------------

def test_min_words_passes_at_exact_limit():
    assert contents_check.chapter_min_words([chapter(1, "A", [filler(config.MIN_CHAPTER_WORDS)])])["passed"]


def test_min_words_fails_one_below_limit_and_names_chapter():
    result = contents_check.chapter_min_words([chapter(1, "A", [filler(config.MIN_CHAPTER_WORDS)]),
                                               chapter(2, "Short One", [filler(config.MIN_CHAPTER_WORDS - 1)])])
    assert not result["passed"]
    assert "chapter 2 (Short One)" in result["detail"] and "chapter 1" not in result["detail"]


def test_min_words_does_not_count_key_lessons():
    short = chapter(1, "A", [filler(100)], key_lessons=[filler(1000)])
    assert not contents_check.chapter_min_words([short])["passed"]


def test_min_words_counts_words_across_blocks():
    assert contents_check.chapter_min_words([chapter(1, "A", [filler(150), filler(150)])])["passed"]


# --- chapter_title_at_start ----------------------------------------------------------------------------

def test_title_found_at_start_passes():
    ch = chapter(1, "CHAPTER 1 | THE NEW RULES", ["CHAPTER 1", "THE NEW RULES", filler(400)])
    assert contents_check.chapter_title_at_start([ch])["passed"]


def test_title_order_does_not_matter():
    ch = chapter(1, "Alpha Beta", ["Beta", "Alpha", filler(400)])
    assert contents_check.chapter_title_at_start([ch])["passed"]


def test_title_with_punctuation_matches_like_the_book_text():
    ch = chapter(4, "CHAPTER 4 | BEWARE “YES”—MASTER “NO”", ["CHAPTER 4", "BEWARE “YES”—MASTER “NO”", filler(400)])
    assert contents_check.chapter_title_at_start([ch])["passed"]


def test_pipe_in_title_is_just_punctuation():
    ch = chapter(1, "One | Two", ["One Two", filler(400)])
    assert contents_check.chapter_title_at_start([ch])["passed"]


def test_title_missing_a_word_fails_and_names_the_word():
    ch = chapter(3, "The Missing Piece", ["The Piece", filler(400)])
    result = contents_check.chapter_title_at_start([ch])
    assert not result["passed"]
    assert "chapter 3 (The Missing Piece)" in result["detail"] and "missing words: missing" in result["detail"]


def test_title_after_the_search_window_fails():
    ch = chapter(1, "Late Title", [filler(config.TITLE_SEARCH_TOKENS), "Late Title"])
    assert not contents_check.chapter_title_at_start([ch])["passed"]


def test_title_inside_the_search_window_passes_at_last_token():
    ch = chapter(1, "Edge", [filler(config.TITLE_SEARCH_TOKENS - 1), "Edge", filler(100)])
    assert contents_check.chapter_title_at_start([ch])["passed"]


def test_title_with_no_words_fails():
    ch = chapter(1, "***", [filler(400)])
    result = contents_check.chapter_title_at_start([ch])
    assert not result["passed"] and "no words" in result["detail"]


def test_title_not_searched_in_key_lessons():
    ch = chapter(1, "Hidden", [filler(400)], key_lessons=["Hidden"])
    assert not contents_check.chapter_title_at_start([ch])["passed"]


def test_chapter_with_no_text_blocks_fails_title_check():
    assert not contents_check.chapter_title_at_start([chapter(1, "Title", [])])["passed"]


# --- run_checks ---------------------------------------------------------------------------------------------

def test_run_checks_returns_all_five_records_in_order_and_logs_each(caplog):
    ch = chapter(1, "Alpha", ["Alpha", filler(400)])
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        results = contents_check.run_checks([entry("Alpha", 0)], [ch])
    assert [r["name"] for r in results] == [
        "toc_targets_exist", "toc_in_reading_order", "at_least_one_chapter",
        "chapter_min_words", "chapter_title_at_start"]
    assert all(set(r) == {"name", "passed", "detail"} for r in results)
    assert all(r["passed"] for r in results)
    assert caplog.text.count("check ") >= 5


def test_run_checks_logs_failures_without_raising(caplog):
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        results = contents_check.run_checks([], [])
    assert not results[2]["passed"]
    assert "FAILED" in caplog.text
