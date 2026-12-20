"""Builds small book PDFs by hand: pages of text lines, an outline (bookmarks) and optional metadata.

The file is plain PDF syntax with a correct cross-reference table, so pypdf reads it like a real file.
A blank line in a page is written as a line holding one space, which is how the text of a real book
PDF comes out of pypdf. Each page starts with a page number line, like the PDFs the tool is made for.
"""
from dataclasses import dataclass, field
from typing import List

from tests.epub_factory import words

# A page number that no page has: a bookmark with this page points outside the book.
MISSING_PAGE = 999
_MISSING_PAGE_OBJECT = 9999
_FONT_OBJECT = 3
_FIRST_PAGE_OBJECT = 4


@dataclass
class Mark:
    """One bookmark: a title, the 1-based page it points to and its child bookmarks."""
    title: str
    page: int
    children: List["Mark"] = field(default_factory=list)


def _escape(text):
    """Escape the characters that end or open a PDF string."""
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _page_stream(lines, number, show_number, blank_after_number=False):
    """The drawing commands of one page: the page number line, then each line of text below it.

    With blank_after_number a blank line follows the page number line, as in some real PDFs.
    """
    head = [" ", str(number)] + ([" "] if blank_after_number else [])
    shown = (head if show_number else []) + list(lines)
    rows = "".join(f"BT /F1 10 Tf 40 {760 - 12 * index} Td ({_escape(line or ' ')}) Tj ET\n"
                   for index, line in enumerate(shown))
    return f"<< /Length {len(rows)} >>\nstream\n{rows}endstream"


def _page_object_number(page):
    """The object number of a 1-based page; a page that does not exist gets a missing object."""
    return _FIRST_PAGE_OBJECT + 2 * (page - 1) if 1 <= page else _MISSING_PAGE_OBJECT


def _flatten_outline(marks, page_count, first_number, parent_number):
    """Object texts for these sibling bookmarks and all below them; returns ({number: text}, count)."""
    texts, numbers, next_number, counts = {}, [], first_number, []
    for mark in marks:
        numbers.append(next_number)
        children, count = _flatten_outline(mark.children, page_count, next_number + 1, next_number)
        counts.append((mark, children, count))
        next_number += 1 + count
    for index, (mark, children, count) in enumerate(counts):
        number = numbers[index]
        page = mark.page if mark.page <= page_count else MISSING_PAGE
        parts = [f"/Title ({_escape(mark.title)})", f"/Parent {parent_number} 0 R",
                 f"/Dest [{_page_object_number(page)} 0 R /Fit]"]
        if index > 0:
            parts.append(f"/Prev {numbers[index - 1]} 0 R")
        if index + 1 < len(numbers):
            parts.append(f"/Next {numbers[index + 1]} 0 R")
        if mark.children:
            parts.append(f"/First {number + 1} 0 R /Last {_last_child(mark, number)} 0 R /Count {count}")
        texts[number] = "<< " + " ".join(parts) + " >>"
        texts.update(children)
    return texts, next_number - first_number


def _last_child(mark, number):
    """The object number of the last direct child of a bookmark whose own number is `number`."""
    child = number + 1
    for index, sibling in enumerate(mark.children):
        if index == len(mark.children) - 1:
            return child
        child += 1 + _size(sibling)
    return child


def _size(mark):
    """How many bookmarks are below this one, at any depth."""
    return sum(1 + _size(child) for child in mark.children)


def write_book_pdf(path, pages, outline=(), *, show_page_numbers=True, title=None, author=None,
                   blank_after_number=False):
    """Write a PDF with the given pages (each a list of text lines) and bookmarks; return the path."""
    count = len(pages)
    outline_number = _FIRST_PAGE_OBJECT + 2 * count
    info_number = None
    objects = {1: "<< /Type /Catalog /Pages 2 0 R"
                  + (f" /Outlines {outline_number} 0 R" if outline else "") + " >>",
               2: "<< /Type /Pages /Kids [" + " ".join(f"{_page_object_number(p)} 0 R" for p in range(1, count + 1))
                  + f"] /Count {count} >>",
               _FONT_OBJECT: "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"}
    for number, lines in enumerate(pages, start=1):
        page_object = _page_object_number(number)
        objects[page_object] = (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {page_object + 1} 0 R "
                                f"/Resources << /Font << /F1 {_FONT_OBJECT} 0 R >> >> >>")
        objects[page_object + 1] = _page_stream(lines, number, show_page_numbers, blank_after_number)
    next_number = outline_number
    if outline:
        items, size = _flatten_outline(list(outline), count, outline_number + 1, outline_number)
        objects[outline_number] = (f"<< /Type /Outlines /First {outline_number + 1} 0 R "
                                   f"/Last {_last_top_level(list(outline), outline_number + 1)} 0 R /Count {size} >>")
        objects.update(items)
        next_number = outline_number + 1 + size
    if title is not None or author is not None:
        info_number = next_number
        fields = ([f"/Title ({_escape(title)})"] if title is not None else []) + \
                 ([f"/Author ({_escape(author)})"] if author is not None else [])
        objects[info_number] = "<< " + " ".join(fields) + " >>"
    return _write_objects(path, objects, info_number)


def _last_top_level(marks, first_number):
    """The object number of the last top-level bookmark."""
    number = first_number
    for index, mark in enumerate(marks):
        if index == len(marks) - 1:
            return number
        number += 1 + _size(mark)
    return number


def _write_objects(path, objects, info_number):
    """Write the numbered objects with their cross-reference table.

    A number below the highest one that has no object (a bookmark that points to a page that does not
    exist) is written as a free entry.
    """
    last = max(objects)
    body, offsets = "%PDF-1.4\n", {}
    for number in sorted(objects):
        offsets[number] = len(body)
        body += f"{number} 0 obj\n{objects[number]}\nendobj\n"
    xref_at = len(body)
    body += f"xref\n0 {last + 1}\n0000000000 65535 f \n"
    body += "".join(f"{offsets[n]:010d} 00000 n \n" if n in offsets else "0000000000 65535 f \n"
                    for n in range(1, last + 1))
    info = f" /Info {info_number} 0 R" if info_number else ""
    body += f"trailer\n<< /Size {last + 1} /Root 1 0 R{info} >>\nstartxref\n{xref_at}\n%%EOF\n"
    path.write_bytes(body.encode("latin-1"))
    return path


def filler(count, per_line=12, prefix="word"):
    """`count` distinct filler words as lines of `per_line` words."""
    items = words(count, prefix).split()
    return [" ".join(items[i:i + per_line]) for i in range(0, len(items), per_line)]


def chapter_page(number, title, count=320):
    """One page: a heading, a blank line, a paragraph of filler, a blank line."""
    return [f"{number}. {title}", " "] + filler(count, prefix=f"c{number}w") + [" "]
