import logging
import zipfile

import pytest
from lxml import etree

from bookpractice import config, epub_reader
from bookpractice.errors import BookError
from tests.epub_factory import Toc, build_epub, chapter_body, standard_book, words, xhtml


def read(path):
    return epub_reader.read_book(path)


def single_doc_book(path, body, **kwargs):
    kwargs.setdefault("toc", [Toc("Start", "d.xhtml")])
    return build_epub(path, documents={"d.xhtml": xhtml(body)}, **kwargs)


# --- input file type -----------------------------------------------------------

def test_pdf_is_rejected_with_exact_message(tmp_path):
    pdf = tmp_path / "book.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    with pytest.raises(BookError) as error:
        epub_reader.require_epub(pdf)
    assert str(error.value) == "PDF input is not supported yet. Use an EPUB."


def test_pdf_suffix_check_ignores_case(tmp_path):
    with pytest.raises(BookError, match="PDF input is not supported yet"):
        epub_reader.require_epub(tmp_path / "BOOK.PDF")


def test_other_file_type_is_rejected(tmp_path):
    with pytest.raises(BookError, match="Unsupported book file type '.txt'"):
        epub_reader.require_epub(tmp_path / "book.txt")


def test_missing_epub_file_is_rejected(tmp_path):
    with pytest.raises(BookError, match="was not found"):
        epub_reader.require_epub(tmp_path / "nothing.epub")


def test_existing_epub_is_accepted(epub_path):
    standard_book(epub_path)
    epub_reader.require_epub(epub_path)


# --- hostile or broken archives --------------------------------------------------

def test_not_a_zip(epub_path):
    epub_path.write_text("this is not a zip file")
    with pytest.raises(BookError, match="not a valid EPUB"):
        read(epub_path)


def test_missing_container_xml(epub_path):
    build_epub(epub_path, documents={"d.xhtml": xhtml("<p>x</p>")}, container=False)
    with pytest.raises(BookError, match="META-INF/container.xml"):
        read(epub_path)


def test_container_without_rootfile(epub_path):
    with zipfile.ZipFile(epub_path, "w") as archive:
        archive.writestr(config.CONTAINER_PATH, "<container><rootfiles/></container>")
    with pytest.raises(BookError, match="does not say where its main file is"):
        read(epub_path)


def test_container_that_is_not_xml(epub_path):
    with zipfile.ZipFile(epub_path, "w") as archive:
        archive.writestr(config.CONTAINER_PATH, "<<<not xml")
    with pytest.raises(BookError, match="is not valid XML"):
        read(epub_path)


def test_opf_missing_from_archive(epub_path):
    with zipfile.ZipFile(epub_path, "w") as archive:
        archive.writestr(config.CONTAINER_PATH,
                         '<container><rootfiles><rootfile full-path="gone.opf"/></rootfiles></container>')
    with pytest.raises(BookError, match="missing a file it depends on: gone.opf"):
        read(epub_path)


def test_oversized_member_is_rejected_before_reading(epub_path, monkeypatch):
    standard_book(epub_path)
    monkeypatch.setattr(config, "MAX_MEMBER_BYTES", 100)
    with pytest.raises(BookError, match="file that is too large"):
        read(epub_path)


def test_real_oversized_member_over_default_limit(epub_path):
    # 51 MB of zeros compresses to a few KB, so this checks the declared size, not the file size.
    standard_book(epub_path, extra_members={"big.bin": b"\0" * (config.MAX_MEMBER_BYTES + 1)})
    assert epub_path.stat().st_size < 1024 * 1024
    with pytest.raises(BookError, match="file that is too large"):
        read(epub_path)


def test_total_size_over_limit_is_rejected(epub_path, monkeypatch):
    standard_book(epub_path)
    monkeypatch.setattr(config, "MAX_TOTAL_BYTES", 500)
    with pytest.raises(BookError, match="EPUB is too large"):
        read(epub_path)


def test_member_that_fails_to_decompress_is_reported(epub_path):
    standard_book(epub_path)
    data = bytearray(epub_path.read_bytes())
    # Corrupt the compressed bytes of book.xhtml (the CRC check then fails when it is read).
    marker = data.index(b"book.xhtml") + len("book.xhtml")
    for offset in range(marker + 5, marker + 25):
        data[offset] ^= 0xFF
    epub_path.write_bytes(bytes(data))
    with pytest.raises(BookError, match="could not be read"):
        read(epub_path)


def test_spine_item_not_in_manifest_is_rejected(epub_path):
    standard_book(epub_path)
    with zipfile.ZipFile(epub_path) as source:
        members = {n: source.read(n) for n in source.namelist()}
    opf = members["OEBPS/content.opf"].decode().replace('<itemref idref="d0"/>', '<itemref idref="zzz"/>')
    members["OEBPS/content.opf"] = opf.encode()
    with zipfile.ZipFile(epub_path, "w") as target:
        for name, data in members.items():
            target.writestr(name, data)
    with pytest.raises(BookError, match="unknown item: zzz"):
        read(epub_path)


def test_manifest_item_without_href_is_rejected(epub_path):
    with zipfile.ZipFile(epub_path, "w") as archive:
        archive.writestr(config.CONTAINER_PATH,
                         '<container><rootfiles><rootfile full-path="c.opf"/></rootfiles></container>')
        archive.writestr("c.opf", "<package><manifest><item id='a'/></manifest></package>")
    with pytest.raises(BookError, match="manifest entry without an id or a link"):
        read(epub_path)


SECRET = "TOP-SECRET-CONTENT"


def hostile_page(secret_path, body):
    """An XHTML page whose internal DTD declares entities that read a local file and a big string."""
    return ('<?xml version="1.0"?><!DOCTYPE html ['
            f'<!ENTITY xxe SYSTEM "file://{secret_path}"><!ENTITY big "EXPANDED">'
            f'<!ENTITY nbsp SYSTEM "file://{secret_path}">]>'
            f'<html xmlns="http://www.w3.org/1999/xhtml"><body>{body}</body></html>')


@pytest.fixture
def secret_file(tmp_path):
    path = tmp_path / "secret.txt"
    path.write_text(SECRET)
    return path


def test_external_entity_reference_is_rejected_and_file_not_read(epub_path, secret_file):
    page = hostile_page(secret_file, "<p>before &xxe; after</p>")
    build_epub(epub_path, documents={"d.xhtml": page}, toc=[Toc("Start", "d.xhtml")])
    with pytest.raises(BookError, match="entity it cannot read: &xxe;") as error:
        read(epub_path)
    assert SECRET not in str(error.value)


def test_internal_entity_reference_is_rejected_not_expanded(epub_path, secret_file):
    page = hostile_page(secret_file, "<p>x &big; y</p>")
    build_epub(epub_path, documents={"d.xhtml": page}, toc=[Toc("Start", "d.xhtml")])
    with pytest.raises(BookError, match="entity it cannot read: &big;"):
        read(epub_path)


def test_hostile_redefinition_of_a_standard_entity_gives_the_standard_character(epub_path, secret_file):
    """The page declares nbsp as a file; the text around it survives and the file is never read."""
    page = hostile_page(secret_file, "<p>before&nbsp;after</p><p>next</p>")
    build_epub(epub_path, documents={"d.xhtml": page}, toc=[Toc("Start", "d.xhtml")])
    texts = [block.text for block in read(epub_path).blocks]
    assert texts == ["before after", "next"]
    assert all(SECRET not in text for text in texts)


def test_external_dtd_is_never_fetched(epub_path):
    # The DTD address is unreachable on purpose; a fetch would fail or hang.
    page = ('<?xml version="1.0"?><!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" '
            '"http://127.0.0.1:9/never.dtd"><html xmlns="http://www.w3.org/1999/xhtml"><body>'
            "<p>fine</p></body></html>")
    build_epub(epub_path, documents={"d.xhtml": page}, toc=[Toc("Start", "d.xhtml")])
    assert [b.text for b in read(epub_path).blocks] == ["fine"]


# --- named entities under a DOCTYPE ------------------------------------------------------

XHTML11_DOCTYPE = ('<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" '
                   '"http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">')
NCX_DOCTYPE = ('<!DOCTYPE ncx PUBLIC "-//NISO//DTD ncx 2005-1//EN" '
               '"http://www.daisy.org/z3986/2005/ncx-2005-1.dtd">')


def replace_member(path, name, data):
    """Rewrite one member of an existing EPUB with new bytes."""
    with zipfile.ZipFile(path) as source:
        members = {n: source.read(n) for n in source.namelist()}
    members[name] = data
    with zipfile.ZipFile(path, "w") as target:
        for member_name, member_data in members.items():
            target.writestr(member_name, member_data)


def edit_member(path, name, old, new):
    """Replace text inside one member of an existing EPUB; the old text must be there."""
    with zipfile.ZipFile(path) as source:
        data = source.read(name)
    assert old in data
    replace_member(path, name, data.replace(old, new))


def test_xhtml_with_doctype_keeps_named_entities(epub_path):
    page = (f'<?xml version="1.0"?>{XHTML11_DOCTYPE}<html xmlns="http://www.w3.org/1999/xhtml"><body>'
            "<p>one&nbsp;two &rsquo;x&rsquo; <b>a&amp;b</b>&hellip;z</p>"
            "<p>&lt;tag&gt; &#8212; &#x41;</p></body></html>")
    build_epub(epub_path, documents={"d.xhtml": page}, toc=[Toc("Start", "d.xhtml")])
    texts = [b.text for b in read(epub_path).blocks]
    assert texts == ["one two ’x’ a&b…z", "<tag> — A"]


def test_entity_at_start_between_elements_and_at_end_of_block(epub_path):
    page = (f'<?xml version="1.0"?>{XHTML11_DOCTYPE}<html xmlns="http://www.w3.org/1999/xhtml"><body>'
            "<p>&ldquo;<i>quoted</i>&rdquo;</p><p><i>a</i>&nbsp;<i>b</i></p></body></html>")
    build_epub(epub_path, documents={"d.xhtml": page}, toc=[Toc("Start", "d.xhtml")])
    assert [b.text for b in read(epub_path).blocks] == ["“quoted”", "a b"]


def test_entity_in_bold_heading_keeps_heading_flag(epub_path):
    page = (f'<?xml version="1.0"?>{XHTML11_DOCTYPE}<html xmlns="http://www.w3.org/1999/xhtml"><body>'
            "<p><b>KEY&nbsp;LESSONS</b></p></body></html>")
    build_epub(epub_path, documents={"d.xhtml": page}, toc=[Toc("Start", "d.xhtml")])
    block = read(epub_path).blocks[0]
    assert (block.text, block.is_heading) == ("KEY LESSONS", True)


def test_ncx_with_doctype_keeps_entities_in_titles(epub_path):
    standard_book(epub_path, toc_kind="ncx")
    ncx = ('<?xml version="1.0"?>' + NCX_DOCTYPE +
           '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx-2005-1/" version="2005-1"><navMap>'
           '<navPoint id="n1"><navLabel><text>Don&rsquo;t Feel &amp; <i>Label</i></text></navLabel>'
           '<content src="book.xhtml#c1"/></navPoint></navMap></ncx>')
    replace_member(epub_path, "OEBPS/toc.ncx", ncx.encode())
    assert read(epub_path).toc[0].title == "Don’t Feel & Label"


def test_nav_with_doctype_keeps_entities_in_titles(epub_path):
    standard_book(epub_path, toc_kind="nav")
    nav = ('<?xml version="1.0"?>' + XHTML11_DOCTYPE +
           '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><body>'
           '<nav epub:type="toc"><ol><li><a href="book.xhtml#c1">Don&rsquo;t&nbsp;Feel</a></li></ol></nav>'
           "</body></html>")
    replace_member(epub_path, "OEBPS/nav.xhtml", nav.encode())
    assert read(epub_path).toc[0].title == "Don’t Feel"


def test_unknown_entity_raises_book_error(epub_path):
    page = (f'<?xml version="1.0"?>{XHTML11_DOCTYPE}<html xmlns="http://www.w3.org/1999/xhtml"><body>'
            "<p>one&notarealentity;two</p></body></html>")
    build_epub(epub_path, documents={"d.xhtml": page}, toc=[Toc("Start", "d.xhtml")])
    with pytest.raises(BookError, match="&notarealentity;"):
        read(epub_path)


def test_entity_that_only_starts_with_a_known_name_is_still_unknown(epub_path):
    # "&notarealentity;" begins with the real entity "&not"; it must not turn into a logical-not sign.
    page = (f'<?xml version="1.0"?>{XHTML11_DOCTYPE}<html xmlns="http://www.w3.org/1999/xhtml"><body>'
            "<p>one&notin;two &ampxyz;</p></body></html>")
    build_epub(epub_path, documents={"d.xhtml": page}, toc=[Toc("Start", "d.xhtml")])
    with pytest.raises(BookError, match="&ampxyz;"):
        read(epub_path)


def test_unknown_entity_in_ncx_raises_book_error(epub_path):
    standard_book(epub_path, toc_kind="ncx")
    ncx = ('<?xml version="1.0"?>' + NCX_DOCTYPE +
           '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx-2005-1/"><navMap><navPoint id="n1">'
           "<navLabel><text>Bad &bogus; label</text></navLabel>"
           '<content src="book.xhtml#c1"/></navPoint></navMap></ncx>')
    replace_member(epub_path, "OEBPS/toc.ncx", ncx.encode())
    with pytest.raises(BookError, match="&bogus;"):
        read(epub_path)


# --- parser choice --------------------------------------------------------------

def test_xml_parser_used_for_well_formed_page(epub_path, caplog):
    single_doc_book(epub_path, "<p>hello</p>")
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        read(epub_path)
    assert "parsed OEBPS/d.xhtml with the XML parser" in caplog.text


def test_html_fallback_for_page_that_is_not_xml(epub_path, caplog):
    page = "<html><body><p>caf&eacute; &nbsp;au lait<br>second line</body></html>"
    build_epub(epub_path, documents={"d.xhtml": page}, toc=[Toc("Start", "d.xhtml")])
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        book = read(epub_path)
    assert "falling back to the HTML parser" in caplog.text
    assert "parsed OEBPS/d.xhtml with the HTML parser" in caplog.text
    assert [b.text for b in book.blocks] == ["café au lait second line"]


def test_page_that_neither_parser_can_read(epub_path):
    build_epub(epub_path, documents={"d.xhtml": b""}, toc=[Toc("Start", "d.xhtml")])
    with pytest.raises(BookError, match="could not be read"):
        read(epub_path)


# --- metadata ---------------------------------------------------------------------

def test_title_and_author_are_read(epub_path):
    standard_book(epub_path, title="My Book")
    book = read(epub_path)
    assert (book.title, book.author) == ("My Book", "Ann Author")


def test_missing_title_and_author_are_none(epub_path):
    build_epub(epub_path, documents={"d.xhtml": xhtml("<p>x</p>")}, toc=[Toc("S", "d.xhtml")],
               title=None, author=None)
    book = read(epub_path)
    assert (book.title, book.author) == (None, None)


def test_only_first_creator_is_used(epub_path):
    standard_book(epub_path, author="First Person</dc:creator><dc:creator>Second Person")
    assert read(epub_path).author == "First Person"


def test_opf_in_root_directory(epub_path):
    standard_book(epub_path, opf_dir="")
    assert read(epub_path).spine == ["book.xhtml"]


def test_hrefs_are_url_decoded_and_relative_to_opf(epub_path):
    build_epub(epub_path, documents={"my page.xhtml": xhtml("<p>one</p>")},
               toc=[Toc("S", "my%20page.xhtml")])
    book = read(epub_path)
    assert book.spine == ["OEBPS/my page.xhtml"]
    assert book.toc[0].path == "OEBPS/my page.xhtml"


def test_spine_order_differs_from_manifest_order(epub_path):
    build_epub(epub_path, documents={"a.xhtml": xhtml("<p>A</p>"), "b.xhtml": xhtml("<p>B</p>")},
               spine=["b.xhtml", "a.xhtml"], toc=[Toc("S", "b.xhtml")])
    book = read(epub_path)
    assert [b.text for b in book.blocks] == ["B", "A"]
    assert book.doc_starts == {"OEBPS/b.xhtml": 0, "OEBPS/a.xhtml": 1}


# --- table of contents --------------------------------------------------------------

def test_ncx_toc(epub_path):
    standard_book(epub_path, toc_kind="ncx")
    toc = read(epub_path).toc
    assert [(t.title, t.path, t.anchor) for t in toc][:2] == [
        ("CHAPTER 1 The First Idea", "OEBPS/book.xhtml", "c1"),
        ("CHAPTER 2 The Second Idea", "OEBPS/book.xhtml", "c2"),
    ]


def test_nav_toc_uses_toc_nav_not_landmarks(epub_path):
    standard_book(epub_path, toc_kind="nav")
    toc = read(epub_path).toc
    assert toc[0].title == "CHAPTER 1 The First Idea"
    assert all(entry.title != "landmark" for entry in toc)
    assert len(toc) == 5


def test_nav_is_preferred_when_both_exist(epub_path):
    standard_book(epub_path, toc_kind="both")
    book = read(epub_path)
    assert len(book.toc) == 5


def test_nested_ncx_is_flattened_in_document_order(epub_path):
    toc = [Toc("Part", "d.xhtml#a", [Toc("Child 1", "d.xhtml#b", [Toc("Grandchild", "d.xhtml#c")]),
                                      Toc("Child 2", "d.xhtml#d")]),
           Toc("Last", "d.xhtml#e")]
    single_doc_book(epub_path, "".join(f'<p id="{i}">{i}</p>' for i in "abcde"), toc=toc, toc_kind="ncx")
    assert [e.title for e in read(epub_path).toc] == ["Part", "Child 1", "Grandchild", "Child 2", "Last"]


def test_nested_nav_is_flattened_in_document_order(epub_path):
    toc = [Toc("Part", "d.xhtml#a", [Toc("Child 1", "d.xhtml#b", [Toc("Grandchild", "d.xhtml#c")]),
                                      Toc("Child 2", "d.xhtml#d")]),
           Toc("Last", "d.xhtml#e")]
    single_doc_book(epub_path, "".join(f'<p id="{i}">{i}</p>' for i in "abcde"), toc=toc, toc_kind="nav")
    assert [e.title for e in read(epub_path).toc] == ["Part", "Child 1", "Grandchild", "Child 2", "Last"]


def test_toc_title_whitespace_is_collapsed(epub_path):
    single_doc_book(epub_path, "<p>x</p>", toc=[Toc("A \n  B\u00a0C", "d.xhtml")])
    assert read(epub_path).toc[0].title == "A B C"


def test_toc_entry_without_anchor_has_none(epub_path):
    single_doc_book(epub_path, "<p>x</p>", toc=[Toc("A", "d.xhtml"), Toc("B", "d.xhtml#")])
    assert [e.anchor for e in read(epub_path).toc] == [None, None]


def test_no_toc_at_all(epub_path):
    single_doc_book(epub_path, "<p>x</p>", toc_kind="none")
    with pytest.raises(BookError, match="The book has no table of contents."):
        read(epub_path)


def test_empty_toc_counts_as_no_toc(epub_path):
    single_doc_book(epub_path, "<p>x</p>", toc=[], toc_kind="ncx")
    with pytest.raises(BookError, match="no table of contents"):
        read(epub_path)


def test_ncx_found_by_media_type_when_spine_has_no_toc_attribute(epub_path):
    single_doc_book(epub_path, "<p>x</p>", toc_kind="ncx")
    with zipfile.ZipFile(epub_path) as source:
        members = {n: source.read(n) for n in source.namelist()}
    members["OEBPS/content.opf"] = members["OEBPS/content.opf"].replace(b' toc="ncx"', b"")
    with zipfile.ZipFile(epub_path, "w") as target:
        for name, data in members.items():
            target.writestr(name, data)
    assert read(epub_path).toc[0].title == "Start"


def test_ncx_entry_without_target_is_rejected(epub_path):
    single_doc_book(epub_path, "<p>x</p>", toc_kind="ncx")
    with zipfile.ZipFile(epub_path) as source:
        members = {n: source.read(n) for n in source.namelist()}
    members["OEBPS/toc.ncx"] = members["OEBPS/toc.ncx"].replace(b'<content src="d.xhtml"/>', b"")
    with zipfile.ZipFile(epub_path, "w") as target:
        for name, data in members.items():
            target.writestr(name, data)
    with pytest.raises(BookError, match="entry without a title or a target"):
        read(epub_path)


def test_nav_without_toc_nav_falls_back_to_ncx(epub_path):
    single_doc_book(epub_path, "<p>x</p>", toc_kind="both")
    with zipfile.ZipFile(epub_path) as source:
        members = {n: source.read(n) for n in source.namelist()}
    members["OEBPS/nav.xhtml"] = members["OEBPS/nav.xhtml"].replace(b'epub:type="toc"', b'epub:type="other"')
    with zipfile.ZipFile(epub_path, "w") as target:
        for name, data in members.items():
            target.writestr(name, data)
    assert read(epub_path).toc[0].title == "Start"


def test_nav_in_subfolder_resolves_links_relative_to_nav_file(epub_path):
    build_epub(epub_path, documents={"text/d.xhtml": xhtml('<p id="x">x</p>')},
               toc=[Toc("S", "../text/d.xhtml#x")], toc_kind="none",
               extra_members={})
    # Add a nav document in a different folder by hand.
    with zipfile.ZipFile(epub_path) as source:
        members = {n: source.read(n) for n in source.namelist()}
    nav = ('<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><body>'
           '<nav epub:type="toc"><ol><li><a href="../text/d.xhtml#x">S</a></li></ol></nav></body></html>')
    members["OEBPS/nav/nav.xhtml"] = nav.encode()
    members["OEBPS/content.opf"] = members["OEBPS/content.opf"].replace(
        b"</manifest>",
        b'<item id="nav" href="nav/nav.xhtml" media-type="application/xhtml+xml" properties="nav"/></manifest>')
    with zipfile.ZipFile(epub_path, "w") as target:
        for name, data in members.items():
            target.writestr(name, data)
    entry = read(epub_path).toc[0]
    assert (entry.path, entry.anchor) == ("OEBPS/text/d.xhtml", "x")


# --- blocks ------------------------------------------------------------------------

def blocks_of(body):
    return extract(xhtml(body)).blocks


def extract(document):
    root = etree.fromstring(document.encode())
    return epub_reader.extract_document(root)


def test_block_tags_are_all_collected_in_order():
    body = ("<h1>H1</h1><h6>H6</h6><p>P</p><ul><li>LI</li></ul><pre>PRE</pre>"
            "<blockquote>BQ</blockquote><dl><dt>DT</dt><dd>DD</dd></dl>"
            "<table><tr><td>TD</td></tr></table><figure><figcaption>FC</figcaption></figure>")
    assert [b.text for b in blocks_of(body)] == ["H1", "H6", "P", "LI", "PRE", "BQ", "DT", "DD", "TD", "FC"]


def test_text_in_an_inline_element_inside_a_div_is_read():
    assert [b.text for b in blocks_of("<div><span>found</span></div><p>kept</p>")] == ["found", "kept"]


def test_whitespace_runs_newlines_and_nbsp_collapse():
    block = blocks_of("<p>  one\n\n two\u00a0\u00a0three \t four  </p>")[0]
    assert block.text == "one two three four"


def test_empty_and_whitespace_only_blocks_are_dropped():
    assert [b.text for b in blocks_of("<p></p><p>   \n </p><p>\u00a0</p><p>real</p>")] == ["real"]


def test_nested_containers_are_separate_blocks_and_never_duplicated():
    # Changed by the single run rule: a container inside a container used to be folded
    # into the outer block ("inner one inner two", "a b"); now each run is its own block.
    blocks = blocks_of("<blockquote><p>inner one</p><p>inner two</p></blockquote><ul><li>a<ul><li>b</li></ul></li></ul>")
    assert [b.text for b in blocks] == ["inner one", "inner two", "a", "b"]


def test_inline_markup_is_joined_without_extra_space():
    assert blocks_of("<p>I<i>talic</i> and <b>bold</b>.</p>")[0].text == "Italic and bold."


def test_line_break_separates_words():
    assert blocks_of("<p>one<br/>two</p>")[0].text == "one two"


def test_comment_inside_block_is_ignored_but_its_tail_is_kept():
    assert blocks_of("<p>one<!-- hidden -->two</p>")[0].text == "onetwo"


def test_h1_to_h6_are_headings():
    assert all(b.is_heading for b in blocks_of("<h1>a</h1><h2>b</h2><h3>c</h3><h4>d</h4><h5>e</h5><h6>f</h6>"))


@pytest.mark.parametrize("html, expected", [
    ("<p><b>All bold</b></p>", True),
    ("<p><strong>All strong</strong></p>", True),
    ("<p><b>Bold</b> <strong>and strong</strong></p>", True),
    ("<p><b>Bold <i>with italic inside</i></b></p>", True),
    ("<p><b>Bold</b> then plain</p>", False),
    ("<p>Plain then <b>bold</b></p>", False),
    ("<p>Plain only</p>", False),
    ("<p><i>Italic only</i></p>", False),
    ("<p><b>Bold</b><i>italic</i></p>", False),
])
def test_bold_heading_detection(html, expected):
    assert blocks_of(html)[0].is_heading is expected


def test_bold_whitespace_gap_does_not_break_all_bold():
    assert blocks_of("<p><b>One</b> <b>Two</b></p>")[0].is_heading is True


# --- anchors -----------------------------------------------------------------------

def anchors_of(body):
    return extract(xhtml(body)).anchors


def test_anchor_on_empty_a_inside_block_maps_to_that_block():
    assert anchors_of('<p>first</p><p><a id="x"></a>second</p>')["x"] == 1


def test_anchor_on_block_itself():
    assert anchors_of('<p>first</p><p id="x">second</p>')["x"] == 1


def test_anchor_on_wrapper_div_maps_to_its_first_block():
    assert anchors_of('<p>first</p><div id="x"><p>second</p><p>third</p></div>')["x"] == 1


def test_anchor_on_empty_element_between_blocks_maps_to_next_block():
    assert anchors_of('<p>first</p><span id="x"></span><p>second</p>')["x"] == 1


def test_anchor_on_nested_element_inside_block():
    assert anchors_of('<p>first</p><p>a <span><i id="x">b</i></span></p>')["x"] == 1


def test_anchor_after_last_block_maps_to_end_of_document():
    assert anchors_of('<p>first</p><div id="x"></div>')["x"] == 1


def test_anchor_on_empty_dropped_block_maps_to_next_block():
    assert anchors_of('<p>first</p><p id="x"></p><p>second</p>')["x"] == 1


def test_duplicate_ids_keep_the_first(caplog):
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        anchors = anchors_of('<p id="x">a</p><p id="x">b</p>')
    assert anchors["x"] == 0
    assert "duplicate id 'x' ignored" in caplog.text


def test_global_anchor_indexes_include_earlier_documents(epub_path):
    build_epub(epub_path,
               documents={"a.xhtml": xhtml("<p>a1</p><p>a2</p>"), "b.xhtml": xhtml('<p>b1</p><p id="t">b2</p>')},
               toc=[Toc("S", "a.xhtml")])
    book = read(epub_path)
    assert book.anchors[("OEBPS/b.xhtml", "t")] == 3
    assert book.doc_starts == {"OEBPS/a.xhtml": 0, "OEBPS/b.xhtml": 2}


def test_same_id_in_two_documents_is_kept_per_document(epub_path):
    build_epub(epub_path,
               documents={"a.xhtml": xhtml('<p id="t">a</p>'), "b.xhtml": xhtml('<p id="t">b</p>')},
               toc=[Toc("S", "a.xhtml")])
    book = read(epub_path)
    assert book.anchors[("OEBPS/a.xhtml", "t")] == 0
    assert book.anchors[("OEBPS/b.xhtml", "t")] == 1


@pytest.mark.parametrize("style", ["a", "p", "div"])
def test_standard_book_anchor_styles_all_resolve(epub_path, style):
    standard_book(epub_path, anchor=style)
    book = read(epub_path)
    first = book.anchors[("OEBPS/book.xhtml", "c1")]
    assert book.blocks[first].text == "CHAPTER 1"


# --- text directly inside a div -------------------------------------------------------------

def test_div_with_direct_text_is_a_block_including_its_inline_children():
    assert [b.text for b in blocks_of("<div>loose text<span> more</span></div><p>kept</p>")] == [
        "loose text more", "kept"]


def test_div_text_after_an_inline_child_counts_as_direct_text():
    assert [b.text for b in blocks_of("<div><b>Head</b> tail</div>")] == ["Head tail"]


def test_div_with_only_whitespace_between_blocks_adds_no_block():
    assert [b.text for b in blocks_of("<div>\n  <p>a</p>\n  <p>b</p>\n</div>")] == ["a", "b"]


def test_div_without_direct_text_is_only_walked():
    assert [b.text for b in blocks_of("<div><div><p>a</p></div></div>")] == ["a"]


def test_div_text_around_a_nested_block_gives_separate_blocks_without_duplicates():
    assert [b.text for b in blocks_of("<div>intro <p>one</p> end</div>")] == ["intro", "one", "end"]


def test_div_text_around_inline_wrapper_that_contains_a_block_is_split():
    assert [b.text for b in blocks_of("<div>intro<span><p>one</p></span>end</div>")] == ["intro", "one", "end"]


def test_div_nested_blocks_are_read_once():
    blocks = blocks_of("<div>x<blockquote><p>a</p></blockquote>y<ul><li>b</li></ul></div>")
    assert [b.text for b in blocks] == ["x", "a", "y", "b"]


def test_div_inside_a_text_run_ends_the_run():
    assert [b.text for b in blocks_of("<div>a<div>b</div>c</div>")] == ["a", "b", "c"]


def test_div_line_break_and_comment_inside_run():
    assert [b.text for b in blocks_of("<div>a<br/>b<!-- hidden -->c</div>")] == ["a bc"]


def test_div_run_of_only_bold_text_after_a_block_is_a_heading():
    blocks = blocks_of("<div>intro<p>x</p><b>KEY LESSONS</b></div>")
    assert [(b.text, b.is_heading) for b in blocks] == [("intro", False), ("x", False), ("KEY LESSONS", True)]


def test_div_run_with_plain_text_is_not_a_heading():
    assert blocks_of("<div><b>Bold</b> and plain</div>")[0].is_heading is False


def test_div_text_with_nbsp_entities_collapses_to_one_space(epub_path):
    page = (f'<?xml version="1.0"?>{XHTML11_DOCTYPE}<html xmlns="http://www.w3.org/1999/xhtml"><body>'
            "<div>one&nbsp;&nbsp;two</div></body></html>")
    build_epub(epub_path, documents={"d.xhtml": page}, toc=[Toc("Start", "d.xhtml")])
    assert [b.text for b in read(epub_path).blocks] == ["one two"]


def test_div_with_non_breaking_space_characters_collapses_to_one_space():
    assert [b.text for b in blocks_of("<div>one\u00a0\u00a0two</div>")] == ["one two"]


def test_div_anchor_ids_point_at_the_run_block():
    anchors = anchors_of('<p>first</p><div id="d">intro <a id="t"></a><p>one</p><span id="u"></span> tail</div>')
    assert anchors == {"d": 1, "t": 1, "u": 3}


def test_empty_div_id_between_blocks_still_maps_to_next_block():
    assert anchors_of('<p>a</p><div id="e"></div><p>b</p>')["e"] == 1


# --- text that is in no block ----------------------------------------------------------------

def uncaptured(body):
    return extract(xhtml(body)).uncaptured_chars


def test_uncaptured_count_is_zero_when_all_text_is_in_blocks():
    assert uncaptured("<p>abc</p><div>def<p>ghi</p></div><h1>x</h1><div><span>l o\nst</span></div>") == 0


def test_uncaptured_count_ignores_script_style_head_and_comments():
    assert uncaptured("<p>a</p><script>var x = 1;</script><style>p {}</style><!-- note -->") == 0


def test_uncaptured_count_counts_non_space_characters_of_text_missing_from_blocks():
    root = etree.fromstring(xhtml("<p>l o\nst</p><p>abc</p>").encode())
    kept = [epub_reader.Block("abc", False)]
    assert epub_reader._count_uncaptured_chars(root, kept) == 4


def test_uncaptured_count_without_a_body_uses_the_whole_document():
    root = etree.fromstring(b"<root><p>a</p>x y</root>")
    assert epub_reader._count_uncaptured_chars(root, []) == 3
    assert epub_reader.extract_document(root).uncaptured_chars == 0


def test_uncaptured_count_ignores_head_text():
    root = etree.fromstring(b'<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Long title</title></head>'
                            b"<body><p>a</p></body></html>")
    assert epub_reader._count_uncaptured_chars(root, [epub_reader.Block("a", False)]) == 0


def test_uncaptured_count_is_logged_per_document(epub_path, caplog):
    build_epub(epub_path,
               documents={"a.xhtml": xhtml("<p>one</p>"), "b.xhtml": xhtml("<div><span>text</span></div>")},
               toc=[Toc("S", "a.xhtml")])
    with caplog.at_level(logging.DEBUG, logger="bookpractice"):
        read(epub_path)
    assert "document OEBPS/a.xhtml: 1 blocks, 0 ids, starts at block 0, 0 non-space characters" in caplog.text
    assert "document OEBPS/b.xhtml: 1 blocks, 0 ids, starts at block 1, 0 non-space characters" in caplog.text


# --- one run rule: containers end a run, inline elements are transparent -----------------------

def test_probe_bold_heading_before_a_paragraph_inside_a_div():
    blocks = blocks_of("<div><b>KEY LESSONS</b><p>one</p></div>")
    assert [(b.text, b.is_heading) for b in blocks] == [("KEY LESSONS", True), ("one", False)]


def test_probe_bold_heading_alone_in_a_div_followed_by_another_div():
    blocks = blocks_of("<div><b>KEY LESSONS</b></div><div>lesson</div>")
    assert [(b.text, b.is_heading) for b in blocks] == [("KEY LESSONS", True), ("lesson", False)]


def test_probe_sibling_divs_are_separate_blocks():
    assert [b.text for b in blocks_of("<div>intro<div><div>Alpha</div><div>Beta</div></div></div>")] == [
        "intro", "Alpha", "Beta"]


def test_probe_div_inside_a_paragraph_ends_the_paragraph_run():
    assert [b.text for b in blocks_of("<p>a<div>b</div>c</p>")] == ["a", "b", "c"]


def test_probe_inline_wrapper_around_a_container_is_transparent():
    blocks = blocks_of("<div>lead <span>in <p>blk</p> out</span> end</div>")
    assert [b.text for b in blocks] == ["lead in", "blk", "out end"]


@pytest.mark.parametrize("tag", ["section", "article", "aside", "header", "footer", "main", "nav", "figure"])
def test_every_container_tag_ends_a_run(tag):
    assert [b.text for b in blocks_of(f"<div>a<{tag}>b</{tag}>c</div>")] == ["a", "b", "c"]


def test_inline_tags_do_not_end_a_run():
    assert [b.text for b in blocks_of("<p>a<span>b</span><a>c</a><i>d</i><ul>e</ul><table><tr>f</tr></table></p>")] == [
        "abcdef"]


def test_table_cells_are_separate_blocks():
    assert [b.text for b in blocks_of("<table><tr><td>one</td><td>two</td></tr><tr><td>three</td></tr></table>")] == [
        "one", "two", "three"]


def test_heading_tag_run_is_a_heading_even_when_not_bold():
    blocks = blocks_of("<h2>Plain <i>words</i></h2><p>x</p>")
    assert [(b.text, b.is_heading) for b in blocks] == [("Plain words", True), ("x", False)]


def test_every_run_inside_a_heading_tag_is_a_heading_including_nested_containers():
    blocks = blocks_of("<h2>Head<p>inner</p>tail</h2><p>after</p>")
    assert [(b.text, b.is_heading) for b in blocks] == [
        ("Head", True), ("inner", True), ("tail", True), ("after", False)]


def test_div_inside_h1_is_a_heading():
    block = blocks_of('<h1 id="h"><div>CHAPTER 1</div></h1>')[0]
    assert (block.text, block.is_heading) == ("CHAPTER 1", True)


def test_span_inside_h2_is_still_a_heading():
    block = blocks_of("<h2><span>Key Lessons</span></h2>")[0]
    assert (block.text, block.is_heading) == ("Key Lessons", True)


def test_heading_state_does_not_leak_to_the_next_sibling():
    blocks = blocks_of("<h3><div><div>deep</div></div></h3><div>next</div>")
    assert [(b.text, b.is_heading) for b in blocks] == [("deep", True), ("next", False)]


def test_bold_flag_is_inherited_by_a_container_inside_a_bold_element():
    assert blocks_of("<b><p>all bold</p></b>")[0].is_heading is True


def test_bold_wrapper_around_mixed_content_keeps_each_run_separate():
    blocks = blocks_of("<div><b>Bold <span>run</span></b> plain<p>x</p></div>")
    assert [(b.text, b.is_heading) for b in blocks] == [("Bold run plain", False), ("x", False)]


def test_head_script_and_style_text_is_not_book_text():
    page = ('<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Title text</title><style>p{}</style></head>'
            "<body><p>a<script>var x;</script>b</p><style>q{}</style></body></html>")
    blocks = epub_reader.extract_document(etree.fromstring(page.encode())).blocks
    assert [b.text for b in blocks] == ["ab"]


def test_text_directly_in_body_and_in_the_root_is_read():
    page = '<html xmlns="http://www.w3.org/1999/xhtml"><body>top<p>x</p>end</body>tail</html>'
    blocks = epub_reader.extract_document(etree.fromstring(page.encode())).blocks
    assert [b.text for b in blocks] == ["top", "x", "end", "tail"]


def test_anchor_on_a_container_after_pending_text_points_at_the_container():
    # "intro" is a run before the <p>; the id on the <p> must map to the <p>'s block, not to "intro".
    anchors = anchors_of('<div>intro<p id="x">one</p></div>')
    assert anchors["x"] == 1


def test_anchor_on_an_inline_element_maps_to_the_run_that_holds_it():
    assert anchors_of('<p>a <span id="s">b</span></p><p>c</p>')["s"] == 0


def test_anchor_on_an_inline_element_in_an_empty_run_maps_to_the_next_block():
    assert anchors_of('<p>a</p><div><span id="s"></span></div><p>c</p>')["s"] == 1


def test_anchor_on_body_and_on_root():
    page = '<html xmlns="http://www.w3.org/1999/xhtml" id="r"><body id="b"><p>a</p></body></html>'
    anchors = epub_reader.extract_document(etree.fromstring(page.encode())).anchors
    assert anchors == {"r": 0, "b": 0}


def test_ids_inside_ignored_elements_are_not_recorded():
    assert anchors_of('<p>a</p><script id="s">x</script>') == {}


# --- spine and manifest rules -----------------------------------------------------------------------

def test_spine_item_that_is_not_xhtml_is_rejected(epub_path):
    standard_book(epub_path)
    edit_member(epub_path, "OEBPS/content.opf",
                b'id="d0" href="book.xhtml" media-type="application/xhtml+xml"',
                b'id="d0" href="book.xhtml" media-type="text/html"')
    with pytest.raises(BookError, match="not XHTML: OEBPS/book.xhtml"):
        read(epub_path)


def test_spine_item_with_an_image_media_type_is_rejected(epub_path):
    standard_book(epub_path)
    edit_member(epub_path, "OEBPS/content.opf",
                b'id="d0" href="book.xhtml" media-type="application/xhtml+xml"',
                b'id="d0" href="book.xhtml" media-type="image/jpeg"')
    with pytest.raises(BookError, match="not XHTML"):
        read(epub_path)


def test_non_xhtml_item_outside_the_spine_is_fine(epub_path):
    standard_book(epub_path)
    edit_member(epub_path, "OEBPS/content.opf", b"</manifest>",
                b'<item id="pic" href="pic.jpg" media-type="image/jpeg"/></manifest>')
    assert len(read(epub_path).toc) == 5


def test_duplicate_manifest_id_is_rejected(epub_path):
    standard_book(epub_path)
    edit_member(epub_path, "OEBPS/content.opf", b"</manifest>",
                b'<item id="d0" href="other.xhtml" media-type="application/xhtml+xml"/></manifest>')
    with pytest.raises(BookError, match="repeats the id: d0"):
        read(epub_path)
