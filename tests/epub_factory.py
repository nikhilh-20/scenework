"""Builds small EPUB files for tests, written to disk as zip archives.

An EPUB is described by plain data: the content documents (file name -> XHTML
body), the reading order, and a nested table of contents. Helper functions
build typical chapter bodies so each test only states what it cares about.
"""
import zipfile
from pathlib import Path
from urllib.parse import quote

XHTML_NS = "http://www.w3.org/1999/xhtml"
OPS_NS = "http://www.idpf.org/2007/ops"


def words(count, prefix="word"):
    """A filler sentence of `count` distinct words that never matches a chapter title."""
    return " ".join(f"{prefix}{i}" for i in range(count))


def xhtml(body, head=""):
    """Wrap a body fragment in a well-formed XHTML document."""
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<html xmlns="{XHTML_NS}"><head><title>t</title>{head}</head><body>{body}</body></html>'
    )


def chapter_body(number, title, *, anchor="a", anchor_id=None, filler=400,
                 key_lessons=None, key_lessons_text=None):
    """Body of one chapter: a heading, filler text, and optionally a key-lessons part.

    anchor: where the id goes: "a" (empty <a> inside the heading paragraph),
    "p" (on the heading paragraph itself), "div" (on a wrapper div around the
    whole chapter), or None (no id at all).
    key_lessons: None, "b" (bold paragraph) or "h2" (a real heading).
    """
    anchor_id = anchor_id or f"c{number}"
    heading_inner = f"CHAPTER {number}"
    if anchor == "a":
        heading = f'<p><a id="{anchor_id}"></a><b>{heading_inner}</b></p>'
    elif anchor == "p":
        heading = f'<p id="{anchor_id}"><b>{heading_inner}</b></p>'
    else:
        heading = f"<p><b>{heading_inner}</b></p>"
    heading += f"<p><b>{title}</b></p>"
    paragraphs = f"<p>{words(filler, f'ch{number}w')}</p>"
    lessons = ""
    if key_lessons == "b":
        lessons = "<p><b>KEY LESSONS</b></p>"
    elif key_lessons == "h2":
        lessons = "<h2>Key Lessons</h2>"
    if key_lessons:
        lessons += f"<p>{key_lessons_text or 'Lesson one. Lesson two.'}</p>"
    inner = heading + paragraphs + lessons
    if anchor == "div":
        return f'<div id="{anchor_id}">{inner}</div>'
    return inner


class Toc:
    """One table-of-contents item: title, target ("file.xhtml#id"), and children."""

    def __init__(self, title, target, children=()):
        self.title, self.target, self.children = title, target, list(children)


def _ncx(toc_items):
    counter = [0]

    def points(items):
        out = ""
        for item in items:
            counter[0] += 1
            out += (f'<navPoint id="n{counter[0]}" playOrder="{counter[0]}">'
                    f"<navLabel><text>{item.title}</text></navLabel>"
                    f'<content src="{item.target}"/>{points(item.children)}</navPoint>')
        return out

    return ('<?xml version="1.0" encoding="utf-8"?>'
            '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
            f"<docTitle><text>t</text></docTitle><navMap>{points(toc_items)}</navMap></ncx>")


def _nav(toc_items):
    def lists(items):
        out = "<ol>"
        for item in items:
            out += f'<li><a href="{item.target}">{item.title}</a>{lists(item.children) if item.children else ""}</li>'
        return out + "</ol>"

    return (f'<?xml version="1.0" encoding="utf-8"?><html xmlns="{XHTML_NS}" xmlns:epub="{OPS_NS}">'
            '<head><title>Contents</title></head><body>'
            f'<nav epub:type="landmarks"><ol><li><a href="x.xhtml">landmark</a></li></ol></nav>'
            f'<nav epub:type="toc">{lists(toc_items)}</nav></body></html>')


CONTAINER_XML = (
    '<?xml version="1.0"?><container version="1.0" '
    'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
    '<rootfile full-path="{opf}" media-type="application/oebps-package+xml"/>'
    "</rootfiles></container>"
)


def build_epub(path, *, documents, spine=None, toc=(), toc_kind="ncx", title="Test Book",
               author="Ann Author", opf_dir="OEBPS", container=True, extra_members=None):
    """Write an EPUB to `path`.

    documents: {file name: full XHTML text or bytes}; names are relative to opf_dir.
    spine: reading order (file names); defaults to the order of `documents`.
    toc_kind: "ncx" (EPUB2), "nav" (EPUB3), "both", or "none".
    extra_members: {zip member name: bytes} added as-is (for hostile-file tests).
    """
    spine = list(spine if spine is not None else documents)
    items = [f'<item id="d{i}" href="{quote(name)}" media-type="application/xhtml+xml"/>'
             for i, name in enumerate(documents)]
    ids = {name: f"d{i}" for i, name in enumerate(documents)}
    members = {}
    spine_attr = ""
    if toc_kind in ("ncx", "both"):
        items.append('<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>')
        spine_attr = ' toc="ncx"'
        members["toc.ncx"] = _ncx(toc)
    if toc_kind in ("nav", "both"):
        items.append('<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>')
        members["nav.xhtml"] = _nav(toc)
    itemrefs = "".join(f'<itemref idref="{ids[n]}"/>' for n in spine)
    creator = f"<dc:creator>{author}</dc:creator>" if author else ""
    dc_title = f"<dc:title>{title}</dc:title>" if title else ""
    opf = ('<?xml version="1.0" encoding="utf-8"?>'
           '<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
           f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">{dc_title}{creator}</metadata>'
           f'<manifest>{"".join(items)}</manifest>'
           f'<spine{spine_attr}>{itemrefs}</spine></package>')
    prefix = f"{opf_dir}/" if opf_dir else ""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/epub+zip")
        if container:
            archive.writestr("META-INF/container.xml", CONTAINER_XML.format(opf=f"{prefix}content.opf"))
        archive.writestr(f"{prefix}content.opf", opf)
        for name, content in {**documents, **members}.items():
            archive.writestr(f"{prefix}{name}", content)
        for name, data in (extra_members or {}).items():
            archive.writestr(name, data)
    return Path(path)


def standard_book(path, *, toc_kind="ncx", anchor="a", key_lessons=None, title="Test Book",
                  with_back_matter=True, **overrides):
    """Three chapters in one file, plus (optionally) an acknowledgments section and an index.

    key_lessons: None, "b" or "h2"; applied to chapters 2 and 3.
    """
    chapter_titles = {1: "The First Idea", 2: "The Second Idea", 3: "The Third Idea"}
    body = ""
    toc = []
    for number, chapter_title in chapter_titles.items():
        lessons = key_lessons if number > 1 else None
        body += chapter_body(number, chapter_title, anchor=anchor, key_lessons=lessons)
        toc.append(Toc(f"CHAPTER {number} {chapter_title}", f"book.xhtml#c{number}"))
    if with_back_matter:
        body += '<p><a id="ack"></a><b>Acknowledgments</b></p><p>Thanks to everyone.</p>'
        body += '<p><a id="idx"></a><b>Index</b></p><p>apples, 4</p>'
        toc += [Toc("Acknowledgments", "book.xhtml#ack"), Toc("Index", "book.xhtml#idx")]
    options = dict(documents={"book.xhtml": xhtml(body)}, toc=toc, toc_kind=toc_kind, title=title)
    options.update(overrides)
    return build_epub(path, **options)
