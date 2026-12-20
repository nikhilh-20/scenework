import pytest
from pypdf.errors import DependencyError, PdfReadError

from bookpractice import pdf_guard
from bookpractice.errors import BookError


def run(error):
    with pdf_guard.pdf_errors_as_book_errors("encrypted message.", "unreadable message."):
        raise error


def test_a_missing_package_error_gets_the_encrypted_message():
    with pytest.raises(BookError) as caught:
        run(DependencyError("cryptography is required"))
    assert str(caught.value) == "encrypted message."


@pytest.mark.parametrize("error", [PdfReadError("bad"), ValueError("x"), KeyError("k"), RecursionError(), OSError("io")])
def test_any_other_library_error_gets_the_unreadable_message(error):
    with pytest.raises(BookError) as caught:
        run(error)
    assert str(caught.value) == "unreadable message."


def test_a_book_error_inside_the_block_is_kept_as_it_is():
    with pytest.raises(BookError) as caught:
        run(BookError("own message."))
    assert str(caught.value) == "own message."


def test_the_original_error_is_kept_as_the_cause_and_logged(caplog):
    import logging
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        with pytest.raises(BookError) as caught:
            run(ValueError("the detail"))
    assert isinstance(caught.value.__cause__, ValueError)
    assert "the detail" in caplog.text


def test_a_block_that_raises_nothing_passes_through():
    with pdf_guard.pdf_errors_as_book_errors("a.", "b."):
        value = 1 + 1
    assert value == 2
