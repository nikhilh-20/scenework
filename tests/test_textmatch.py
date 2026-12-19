import pytest

from bookpractice import textmatch


@pytest.mark.parametrize("raw, expected", [
    ("‘a’", "'a'"),
    ("it’s", "it's"),
    ("‚low‘", "'low'"),
    ("5′ tall", "5' tall"),
    ("“quoted”", '"quoted"'),
    ("„low“", '"low"'),
    ("5″ long", '5" long'),
    ("a – b", "a-b"),
    ("a — b", "a-b"),
    ("a ‒ b", "a-b"),
    ("a ― b", "a-b"),
    ("a–b", "a-b"),
    ("a - b", "a-b"),
    ("a -b", "a -b"),                # only a dash with a space on both sides is joined
    ("well-known", "well-known"),
    ("a﹘b", "a-b"),                  # U+FE58: NFKC turns it into an em dash, which then maps to "-"
    ("a︱b", "a-b"),                  # U+FE31: NFKC turns it into an em dash
    ("a︲b", "a-b"),                  # U+FE32: NFKC turns it into an en dash
    ("a\u00a0b", "a b"),
    ("a \n\t  b", "a b"),
    ("  padded  ", "padded"),
    ("ﬁne", "fine"),                 # NFKC turns the ligature into letters
    ("Ａｂｃ", "Abc"),                 # NFKC turns full-width letters into plain ones
    ("wait…", "wait..."),            # NFKC expands the ellipsis character
    ("", ""),
    ("   ", ""),
])
def test_normalize_for_match(raw, expected):
    assert textmatch.normalize_for_match(raw) == expected


def test_spaced_hyphen_matches_em_dash_without_spaces():
    assert textmatch.contains_passage("pull the trigger—click it", "pull the trigger - click it")
    assert textmatch.contains_passage("pull the trigger - click it", "pull the trigger—click it")
    assert textmatch.contains_passage("pull the trigger — click it", "pull the trigger—click it")


def test_failed_match_is_logged(caplog):
    import logging
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        assert not textmatch.contains_passage("some text", "other words")
        assert not textmatch.contains_passage("some text", " ")
    assert "passage not found in text: 'other words'" in caplog.text
    assert "empty passage never matches" in caplog.text


def test_case_is_kept():
    assert textmatch.normalize_for_match("Hello WORLD") == "Hello WORLD"


def test_curly_quote_text_matches_straight_quote_passage():
    assert textmatch.contains_passage("He said “don’t go” — twice.", 'said "don\'t go" - twice')


def test_passage_across_a_line_break_matches_with_one_space():
    text = "first paragraph ends here\nsecond paragraph starts here\n"
    assert textmatch.contains_passage(text, "ends here second paragraph")


def test_passage_with_extra_spaces_and_newlines_matches():
    assert textmatch.contains_passage("one two three", "one\n  two\t three")


def test_case_difference_does_not_match():
    assert not textmatch.contains_passage("Ask a calm question", "ask a calm question")


def test_missing_passage_does_not_match():
    assert not textmatch.contains_passage("some text", "other words")


def test_empty_passage_never_matches():
    assert not textmatch.contains_passage("some text", "")
    assert not textmatch.contains_passage("some text", "  \n ")
    assert not textmatch.contains_passage("", "")


def test_passage_must_be_contiguous():
    assert not textmatch.contains_passage("alpha beta gamma delta", "alpha gamma")


def test_word_count():
    assert textmatch.word_count("one two  three\nfour") == 4
    assert textmatch.word_count("") == 0


# --- whole-word matching ---------------------------------------------------------------------------------

@pytest.mark.parametrize("text,passage,expected", [
    ("it sounds like pressure", "sounds like pressure", True),
    ("it sounds like pressured", "sounds like pressure", False),
    ("bathe the pressure", "the pressure", True),
    ("bathe pressure", "the pressure", False),
    ("under  “pressure”", 'under "pressure"', True),
    ("say \"yes", "\"yes", True),
    ("x\"yes", "\"yes", True),
    ("hello, world", "hello,", True),
    ("hello", "", False),
    ("a b c", "a b c", True),
])
def test_contains_whole_words(text, passage, expected):
    assert textmatch.contains_whole_words(text, passage) is expected
