"""Reads a PDF book into the same Book structure that an EPUB gives, so the splitter needs no change.

The PDF is untrusted input. Only its text, its bookmarks and its title and author are read;
nothing in it is run or followed.

What a PDF lacks compared with an EPUB, and what is done about it:
- It has no paragraphs. A line made only of spaces separates two paragraphs (this is how the
  text of the PDFs this tool is meant for comes out of pypdf), and the other lines of a
  paragraph are joined with a space. A paragraph that runs past the end of a page is joined
  with the start of the next page, because the page text then has no blank line at its end.
- It has no table of contents. Its bookmarks (the outline) are used instead. A bookmark points
  to a page, not to a place on the page, so the block where the chapter starts is found by
  comparing the bookmark's title with the blocks of that page, and then of the pages after it
  up to the page of the next bookmark (some bookmarks point a few pages early).
- It has no heading markup. A block is a heading when a bookmark starts there, or when its
  text is a key-lessons heading, so key-lesson sections can still be split off.
"""
import bisect
import logging
import re
import unicodedata
from pathlib import Path

from pypdf import PdfReader

from bookpractice import config, pdf_guard
from bookpractice.book_model import Block, Book, TocEntry
from bookpractice.errors import BookError
from bookpractice.sections import normalize_text

logger = logging.getLogger(__name__)

_LINE_HYPHEN = re.compile(config.PDF_LINE_HYPHEN_PATTERN)


# --- Text of the pages (pure functions on strings) ---------------------------

def page_lines(text):
    """The lines of one page's text, without its leading blank lines and its page number line.

    Each page of the PDFs this tool is meant for starts with a line that holds only the page
    number. The blank lines before that line and the ones right after it are dropped as well,
    because a blank line at the start of a page would otherwise cut a paragraph that continues
    from the previous page.
    A trailing newline ends the last line; it does not add an empty line.
    """
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    first = next((index for index, line in enumerate(lines) if line.strip()), None)
    if first is None:
        return []
    if lines[first].strip().isdecimal():
        first += 1
        while first < len(lines) and not lines[first].strip():
            first += 1
    return lines[first:]


def group_paragraphs(tagged_lines):
    """Group (page number, line) pairs into paragraphs: a list of (start page, lines).

    A blank line (empty or only spaces) ends a paragraph. Pages are not separators, so a
    paragraph whose page ends without a blank line continues on the next page. A paragraph
    belongs to the page where its first line is.
    """
    paragraphs, current = [], None
    for page, line in tagged_lines:
        stripped = line.strip()
        if not stripped:
            current = None
            continue
        if current is None:
            current = (page, [])
            paragraphs.append(current)
        current[1].append(stripped)
    return paragraphs


def join_lines(lines):
    """One line of text from the lines of a paragraph, with single spaces.

    A line that ends with a letter and a hyphen is a word split over two lines, so the next
    line is added with no space. The hyphen is kept: the text then still matches itself when a
    quote is looked up in the chapter.
    """
    text = lines[0]
    for line in lines[1:]:
        text += line if _LINE_HYPHEN.search(text) else " " + line
    return " ".join(text.split())


def squash(text):
    """Lower case with only letters and digits kept, to compare a bookmark title with a heading.

    A title and its heading differ in case, spacing and punctuation ("1.Don't" and "1. Don't").
    NFKC is applied first so that a ligature character (such as the single character for "fi")
    matches the letters it stands for.
    """
    return "".join(ch for ch in unicodedata.normalize("NFKC", text).lower() if ch.isalnum())


# --- Bookmarks ---------------------------------------------------------------

def flatten_leaves(outline):
    """The bookmarks that have no children, in document order.

    pypdf gives the outline as a list where the children of a bookmark are a nested list that
    follows it. Only leaves are kept. A bookmark with children is the book's own name or a part
    heading ("Part II"), which only groups chapters; its page holds little text of its own, so
    keeping it would make a section too short for the chapter word check. The text a part opens
    with (its list of chapters) stays at the end of the chapter before it.
    """
    leaves = []
    for index, item in enumerate(outline):
        if isinstance(item, list):
            leaves.extend(flatten_leaves(item))
            continue
        has_children = index + 1 < len(outline) and isinstance(outline[index + 1], list) and bool(outline[index + 1])
        if not has_children:
            leaves.append(item)
    return leaves


def match_title(squashed_blocks, candidates, title, allow_contains=True):
    """The block among the candidates that holds a bookmark's title, or None. Returns (block index, rule name).

    squashed_blocks is the squashed text of every block; candidates are the indexes of the blocks
    to look at. Rules, in order:
    1. The last candidate whose text starts with the title. The last one, because a part's
       opening page lists its chapter titles before it repeats the first title as a heading.
    2. Else the first candidate whose text contains the title. This finds a title that
       sits inside a longer heading, or one that the bookmarks split in two.
    With allow_contains False only rule 1 is used. A title with no letters or digits matches nothing.
    """
    wanted = squash(title)
    if not wanted:
        return None
    starting = [index for index in candidates if squashed_blocks[index].startswith(wanted)]
    if starting:
        return starting[-1], "starts with the title"
    containing = [index for index in candidates if wanted in squashed_blocks[index]] if allow_contains else []
    if containing:
        return containing[0], "contains the title"
    return None


def pick_start(squashed_blocks, candidates, title):
    """Choose the block where a bookmark's chapter starts, among the blocks of one page.

    The block that match_title finds; else the first candidate (candidates is not empty). The
    title-at-start check of the splitter then decides whether the chapter really starts there.
    """
    return match_title(squashed_blocks, candidates, title) or (candidates[0], "first block of the page")


# --- Building the Book -------------------------------------------------------

def _blocks_on_page(block_pages, page):
    """The indexes of the blocks that start on this page (a possibly empty range)."""
    return range(bisect.bisect_left(block_pages, page), bisect.bisect_right(block_pages, page))


def find_heading(squashed_blocks, block_pages, title, first_page, last_page):
    """Look for a bookmark's heading page by page, from first_page to last_page (both included).

    Returns (block index, rule name, page) for the first page that has a match, or None.
    Bookmarks in real PDFs sometimes point a few pages before the heading they name, so the
    heading is looked for on the following pages too. The caller sets last_page to the page
    of the next bookmark, so the search never reaches into the next chapter. On the following
    pages only a block that starts with the title counts: a block that merely contains the
    title there is more likely a body paragraph that mentions it ("As a conclusion, ...") than
    the heading. The contains rule is used only on the bookmark's own page.
    """
    for page in range(first_page, last_page + 1):
        found = match_title(squashed_blocks, _blocks_on_page(block_pages, page), title,
                            allow_contains=page == first_page)
        if found:
            return found[0], found[1], page
    return None


def _entry_position(squashed_blocks, block_pages, title, page, last_page):
    """The block index where the bookmark at this page starts, and the block to flag as a heading (or None).

    The heading is looked for on the bookmark's page and then on the pages up to last_page. When no
    page has it, the chapter starts at the first paragraph of the bookmark's page, and the
    title-at-start check of the splitter decides whether that is right. A paragraph belongs to
    the page where it starts. When no paragraph starts on the bookmark's page (it only continues a
    paragraph from before), the chapter starts at the first paragraph that starts on a later
    page; with none left, that is the end of the book.
    """
    found = find_heading(squashed_blocks, block_pages, title, page, last_page)
    if found:
        index, rule, found_page = found
        if found_page != page:
            logger.debug("bookmark %r points to page %d but its heading is on page %d",
                         title, page + 1, found_page + 1)
        logger.debug("bookmark %r on page %d -> block %d (%s)", title, found_page + 1, index, rule)
        return index, index
    candidates = _blocks_on_page(block_pages, page)
    if not candidates:
        logger.debug("bookmark %r: no paragraph starts on page %d; using block %d", title, page + 1, candidates.start)
        return candidates.start, None
    logger.debug("bookmark %r: no heading found on pages %d to %d; using the first block of page %d",
                 title, page + 1, last_page + 1, page + 1)
    return candidates[0], candidates[0]


def search_limit(pages, index, page_count):
    """The last page to search for the heading of bookmark `index`: the page of the next bookmark.

    pages holds each bookmark's page (None when it is outside the book). The next bookmark that
    has a valid page sets the limit, and the limit is never before the bookmark's own page; when
    there is no such bookmark the search may run to the last page of the book.
    """
    for later in pages[index + 1:]:
        if later is not None and 0 <= later < page_count:
            return max(later, pages[index])
    return page_count - 1


def merge_label_bookmarks(titles, positions, squashed_blocks):
    """Give a bookmark that is only a label the same start as the bookmark right after it.

    The outline of a PDF is not always a clean tree: a group label such as "About the Book" can be
    a bookmark of its own, followed at once by the first heading of the group. Its block holds
    nothing but the title and the next bookmark starts at the very next block, so its section
    would be one heading with no text and fail the chapter word check. The next bookmark then starts
    where the label does, and the two titles become one section (title and subtitle), as
    bookmarks that point to the same place do. A label in a row of labels passes its start on
    down the row. A bookmark without a position (None) is left as it is.
    """
    merged = list(positions)
    for index in range(len(positions) - 1):
        here, after = positions[index], positions[index + 1]
        if here is None or after is None or after != here + 1 or here >= len(squashed_blocks):
            continue
        wanted = squash(titles[index])
        if wanted and squashed_blocks[here] == wanted:
            logger.debug("bookmark %r is only a label; %r starts at block %d with it",
                         titles[index], titles[index + 1], merged[index])
            merged[index + 1] = merged[index]
    return merged


def _locate_bookmarks(bookmarks, page_count, squashed_blocks, block_pages):
    """The table of contents, the anchors of the bookmarks that point into the book, and the heading blocks.

    bookmarks is a list of (title, page index or None). A bookmark whose page is None or outside
    the pages gets no anchor, so the splitter's table-of-contents check reports it.
    """
    titles = [title for title, _ in bookmarks]
    pages = [page for _, page in bookmarks]
    positions, heading_blocks = [], set()
    for index, (title, page) in enumerate(bookmarks):
        if page is None or not 0 <= page < page_count:
            logger.debug("bookmark %r points to page %r, outside the %d pages; no anchor", title, page, page_count)
            positions.append(None)
            continue
        position, heading = _entry_position(squashed_blocks, block_pages, title, page,
                                                   search_limit(pages, index, page_count))
        positions.append(position)
        if heading is not None:
            heading_blocks.add(heading)
    toc, anchors = [], {}
    for number, (title, position) in enumerate(zip(titles, merge_label_bookmarks(titles, positions, squashed_blocks))):
        toc.append(TocEntry(title, config.PDF_DOCUMENT_NAME, str(number)))
        if position is not None:
            anchors[(config.PDF_DOCUMENT_NAME, str(number))] = position
    return toc, anchors, heading_blocks


def build_book(title, author, page_count, tagged_lines, bookmarks):
    """A Book from the plain data of a PDF: lines tagged with their page, and (title, page) bookmarks."""
    paragraphs = group_paragraphs(tagged_lines)
    texts = [join_lines(lines) for _, lines in paragraphs]
    block_pages = [page for page, _ in paragraphs]
    squashed_blocks = [squash(text) for text in texts]
    toc, anchors, heading_blocks = _locate_bookmarks(bookmarks, page_count, squashed_blocks, block_pages)
    blocks = [Block(text, index in heading_blocks or normalize_text(text) in config.KEY_LESSON_HEADINGS)
              for index, text in enumerate(texts)]
    logger.debug("PDF book built: %d pages, %d blocks, %d bookmarks, %d heading blocks",
                 page_count, len(blocks), len(toc), sum(1 for block in blocks if block.is_heading))
    return Book(title, author, [config.PDF_DOCUMENT_NAME], blocks, anchors, {config.PDF_DOCUMENT_NAME: 0}, toc)


# --- Reading the file (the only part that uses pypdf) ------------------------

def _check_file_size(path):
    """Refuse a file over the size limit before it is opened."""
    size = path.stat().st_size
    if size > config.MAX_BOOK_PDF_BYTES:
        logger.debug("PDF %s is %d bytes, the limit is %d", path, size, config.MAX_BOOK_PDF_BYTES)
        raise BookError(f"The PDF is larger than {config.MAX_BOOK_PDF_BYTES // (1024 * 1024)} MB.")


def _check_page_count(reader):
    """Refuse a PDF with more pages than the limit."""
    count = len(reader.pages)
    if count > config.MAX_BOOK_PDF_PAGES:
        logger.debug("PDF has %d pages, the limit is %d", count, config.MAX_BOOK_PDF_PAGES)
        raise BookError(f"The PDF has more than {config.MAX_BOOK_PDF_PAGES} pages.")
    return count


def _read_bookmarks(reader):
    """(title, page index) of every leaf bookmark; BookError when the PDF has no bookmarks."""
    leaves = flatten_leaves(reader.outline)
    if not leaves:
        logger.debug("PDF has no bookmarks")
        raise BookError(config.PDF_NO_BOOKMARKS_MESSAGE)
    return [(" ".join(str(leaf.title or "").split()), reader.get_destination_page_number(leaf)) for leaf in leaves]


def _read_page_lines(reader):
    """Every line of every page, each paired with its page index."""
    return [(number, line) for number, page in enumerate(reader.pages)
            for line in page_lines(page.extract_text() or "")]


def _metadata_text(reader, name):
    """A title or author from the PDF's metadata, or None when it is missing or empty."""
    value = getattr(reader.metadata, name, None) if reader.metadata else None
    text = " ".join(str(value or "").split())
    return text or None


def read_book(path):
    """Read a PDF file into a Book. Raises BookError for anything unusable."""
    path = Path(path)
    with pdf_guard.pdf_errors_as_book_errors(config.PDF_ENCRYPTED_MESSAGE, config.PDF_UNREADABLE_MESSAGE):
        _check_file_size(path)
        reader = PdfReader(path)
        page_count = _check_page_count(reader)
        bookmarks = _read_bookmarks(reader)
        tagged_lines = _read_page_lines(reader)
        title, author = _metadata_text(reader, "title"), _metadata_text(reader, "author")
    return build_book(title, author, page_count, tagged_lines, bookmarks)
