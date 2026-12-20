import pytest

from bookpractice import book_file, epub_reader, pdf_reader
from bookpractice.errors import BookError
from tests.epub_factory import standard_book


def test_an_epub_gets_the_epub_reader(epub_path):
    standard_book(epub_path)
    assert book_file.reader_for(epub_path) is epub_reader.read_book


def test_a_pdf_gets_the_pdf_reader(tmp_path):
    pdf = tmp_path / "book.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    assert book_file.reader_for(pdf) is pdf_reader.read_book


@pytest.mark.parametrize("name, reader", [("BOOK.PDF", pdf_reader.read_book), ("Book.Pdf", pdf_reader.read_book),
                                           ("BOOK.EPUB", epub_reader.read_book)])
def test_the_extension_is_compared_in_lower_case(tmp_path, name, reader):
    path = tmp_path / name
    path.write_bytes(b"x")
    assert book_file.reader_for(path) is reader


def test_a_path_given_as_text_is_accepted(tmp_path):
    pdf = tmp_path / "book.pdf"
    pdf.write_bytes(b"x")
    assert book_file.reader_for(str(pdf)) is pdf_reader.read_book


@pytest.mark.parametrize("name", ["book.mobi", "book.txt", "book", "book.pdf.zip", "book.docx"])
def test_other_types_are_refused_with_a_plain_message(tmp_path, name):
    path = tmp_path / name
    path.write_bytes(b"x")
    with pytest.raises(BookError) as error:
        book_file.reader_for(path)
    assert str(error.value) == f"Unsupported book file type '{path.suffix}'. Use an EPUB or a PDF."


def test_an_unsupported_type_is_refused_even_when_the_file_is_missing(tmp_path):
    with pytest.raises(BookError, match="Unsupported book file type '.mobi'"):
        book_file.reader_for(tmp_path / "nothing.mobi")


@pytest.mark.parametrize("name", ["nothing.epub", "nothing.pdf"])
def test_a_missing_file_is_refused(tmp_path, name):
    with pytest.raises(BookError, match="The book file was not found"):
        book_file.reader_for(tmp_path / name)


def test_a_folder_named_like_a_book_is_refused(tmp_path):
    folder = tmp_path / "book.pdf"
    folder.mkdir()
    with pytest.raises(BookError, match="was not found"):
        book_file.reader_for(folder)
