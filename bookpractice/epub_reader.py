"""Reads an EPUB file into metadata, ordered text blocks and table-of-contents entries.

The EPUB is untrusted input. It is opened as a zip archive and read member by
member in memory; nothing is ever extracted to disk.

Parsing: the container file, the OPF, the NCX and the nav document are parsed
as XML. A content page is parsed as XML first and, if that fails, with
lxml.html, which is more forgiving. The XML parser never loads a DTD, never
resolves external entities and never uses the network.

Entities: because the XML parser does not resolve entities, it leaves each
named entity (for example &nbsp; or &rsquo;) in the tree as an entity node.
Each such node is replaced by the character that the standard HTML entity
table (html.entities.html5) gives for its name. A name that is not in that table, including any
entity the file declares for itself, makes the book unreadable and raises
BookError. The text of an external or internal entity is never read.
"""
import html.entities
import logging
import posixpath
import re
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import unquote

from lxml import etree
from lxml import html as lxml_html

from bookpractice import config
from bookpractice.errors import BookError

logger = logging.getLogger(__name__)

# Errors the zip library raises for a member it cannot decompress.
_MEMBER_READ_ERRORS = (zipfile.BadZipFile, RuntimeError, NotImplementedError, zlib.error, EOFError)


@dataclass(frozen=True)
class Block:
    """One paragraph-sized piece of book text."""
    text: str
    is_heading: bool


@dataclass(frozen=True)
class TocEntry:
    """One line of the table of contents: its title and where it points."""
    title: str
    path: str
    anchor: Optional[str]


@dataclass(frozen=True)
class ManifestItem:
    """One file the EPUB lists in its manifest."""
    path: str
    media_type: str
    properties: frozenset


@dataclass(frozen=True)
class DocumentContent:
    """Blocks of one document, and for each element id the index of its block.

    The index is local to the document. An id that has no block at or after it
    maps to len(blocks), which is the end of the document.
    """
    blocks: List[Block]
    anchors: Dict[str, int]
    uncaptured_chars: int    # non-space characters of body text that are in no block


@dataclass
class Book:
    """Everything the splitter needs from an EPUB, with block positions counted across all pages."""
    title: Optional[str]
    author: Optional[str]
    spine: List[str]
    blocks: List[Block]
    anchors: Dict[Tuple[str, str], int]    # (document path, element id) -> global block index
    doc_starts: Dict[str, int]             # document path -> global index of its first block
    toc: List[TocEntry]


# --- Input file type -------------------------------------------------------

def require_epub(path):
    """Reject anything that is not an existing EPUB file, before opening it."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == config.PDF_SUFFIX:
        raise BookError("PDF input is not supported yet. Use an EPUB.")
    if suffix != config.EPUB_SUFFIX:
        raise BookError(f"Unsupported book file type '{path.suffix}'. Use an EPUB.")
    if not path.is_file():
        raise BookError(f"The book file was not found: {path}.")


# --- Zip safety ------------------------------------------------------------

def _check_sizes(archive):
    """Refuse oversized members using the sizes in the zip directory, before reading any."""
    total = 0
    for info in archive.infolist():
        if info.file_size > config.MAX_MEMBER_BYTES:
            logger.debug("member %s is %d bytes, over the limit", info.filename, info.file_size)
            raise BookError("The EPUB contains a file that is too large to read safely.")
        total += info.file_size
    if total > config.MAX_TOTAL_BYTES:
        logger.debug("archive total is %d bytes, over the limit", total)
        raise BookError("The EPUB is too large to read safely.")


def _read_member(archive, name):
    """Read one zip member; a missing or undecompressible member becomes a BookError."""
    try:
        return archive.read(name)
    except KeyError as error:
        raise BookError(f"The EPUB is missing a file it depends on: {name}.") from error
    except _MEMBER_READ_ERRORS as error:
        logger.debug("cannot read member %s: %s", name, error)
        raise BookError(f"The EPUB file {name} could not be read.") from error


# --- XML parsing -----------------------------------------------------------

def _hardened_xml_parser():
    """An XML parser that cannot load DTDs, resolve entities or reach the network."""
    return etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)


def _replace_entities(root):
    """Replace every entity node in the tree by its character, keeping the text after it.

    The hardened parser leaves entities such as &nbsp; as separate nodes, and
    text extraction would skip them ("one&nbsp;two" would become "onetwo").
    The standard HTML entity table gives the character for a name. If the name
    is not in it, the entity is a custom one and the book is rejected. The
    table is used directly because html.unescape also accepts a known name
    followed by extra letters ("&notarealentity;" becomes "\u00acarealentity;").
    """
    for entity in list(root.iter(etree.Entity)):
        character = html.entities.html5.get(f"{entity.name};")
        if character is None:
            logger.debug("entity %s has no standard character", entity.text)
            raise BookError(f"The EPUB uses an entity it cannot read: {entity.text}.")
        text = character + (entity.tail or "")
        parent, previous = entity.getparent(), entity.getprevious()
        if previous is not None:
            previous.tail = (previous.tail or "") + text
        else:
            parent.text = (parent.text or "") + text
        parent.remove(entity)


def _parse_hardened(data):
    """Parse XML with the hardened parser and replace entity nodes by their characters."""
    root = etree.fromstring(data, _hardened_xml_parser())
    _replace_entities(root)
    return root


def _parse_xml(data, name):
    """Parse an XML file of the EPUB; a file that is not valid XML becomes a BookError."""
    try:
        return _parse_hardened(data)
    except etree.LxmlError as error:
        logger.debug("cannot parse XML file %s: %s", name, error)
        raise BookError(f"The EPUB file {name} is not valid XML.") from error


def _parse_xhtml(data, name):
    """Parse a content document as XML; if that fails, parse it as forgiving HTML."""
    try:
        root = _parse_hardened(data)
        logger.debug("parsed %s with the XML parser", name)
        return root
    except etree.LxmlError as xml_error:
        logger.debug("XML parser failed on %s (%s); falling back to the HTML parser", name, xml_error)
    try:
        root = lxml_html.document_fromstring(data)
    except etree.LxmlError as error:
        logger.debug("HTML parser failed on %s: %s", name, error)
        raise BookError(f"The EPUB page {name} could not be read.") from error
    logger.debug("parsed %s with the HTML parser", name)
    return root


# --- Small tree helpers ----------------------------------------------------

def _local(node):
    """Tag name without namespace, or None for comments and processing instructions."""
    if not isinstance(node.tag, str):
        return None
    return etree.QName(node).localname


def _find_all(root, name):
    """Every element with this local name, in document order (the root included)."""
    return [node for node in root.iter() if _local(node) == name]


def _find_first(root, name):
    """The first element with this local name in document order, or None."""
    found = _find_all(root, name)
    return found[0] if found else None


def _collapse_space(text):
    """Turn every run of whitespace (newlines and no-break spaces included) into one space."""
    return re.sub(r"\s+", " ", text).strip()


def _resolve_path(base_dir, href):
    """Turn a link into (path inside the zip, anchor or None), relative to base_dir."""
    path_part, _, anchor_part = href.strip().partition("#")
    path = posixpath.normpath(posixpath.join(base_dir, unquote(path_part))) if path_part else ""
    anchor = unquote(anchor_part) or None
    return path, anchor


# --- Container, OPF ----------------------------------------------------------

def _find_opf_path(archive):
    """The path of the OPF file that container.xml points to."""
    root = _parse_xml(_read_member(archive, config.CONTAINER_PATH), config.CONTAINER_PATH)
    for rootfile in _find_all(root, "rootfile"):
        full_path = rootfile.get("full-path")
        if full_path:
            return posixpath.normpath(unquote(full_path))
    raise BookError("The EPUB does not say where its main file is.")


def _metadata_text(opf, name):
    """Text of the first dc:<name> element, or None if absent or blank."""
    metadata = _find_first(opf, "metadata")
    if metadata is None:
        return None
    for child in metadata:
        if _local(child) == name and child.text and child.text.strip():
            return _collapse_space(child.text)
    return None


def _parse_manifest(opf, opf_dir):
    """Map each manifest id to its ManifestItem. Missing or repeated ids are rejected."""
    manifest = {}
    for item in _find_all(opf, "item"):
        item_id, href = item.get("id"), item.get("href")
        if not item_id or not href:
            raise BookError("The EPUB has a manifest entry without an id or a link.")
        if item_id in manifest:
            raise BookError(f"The EPUB manifest repeats the id: {item_id}.")
        path, _ = _resolve_path(opf_dir, href)
        properties = frozenset((item.get("properties") or "").split())
        manifest[item_id] = ManifestItem(path, item.get("media-type") or "", properties)
    return manifest


def _parse_spine(opf, manifest):
    """Document paths in reading order.

    A spine entry that is missing from the manifest, or that is not an XHTML
    page, is rejected: only XHTML pages are read.
    """
    spine = []
    for itemref in _find_all(opf, "itemref"):
        idref = itemref.get("idref")
        if idref not in manifest:
            raise BookError(f"The EPUB reading order names an unknown item: {idref}.")
        item = manifest[idref]
        if item.media_type != config.XHTML_MEDIA_TYPE:
            logger.debug("spine item %s has media type %r", item.path, item.media_type)
            raise BookError(f"The EPUB reading order has a page that is not XHTML: {item.path}.")
        spine.append(item.path)
    return spine


# --- Table of contents -------------------------------------------------------

def _toc_entry(title, href, toc_dir, toc_path):
    """Build a TocEntry. A link with no file part points into the table of contents file itself."""
    path, anchor = _resolve_path(toc_dir, href)
    return TocEntry(_collapse_space(title), path or toc_path, anchor)


def _has_toc_type(nav):
    """True if the nav element is the table of contents (epub:type contains 'toc')."""
    value = nav.get(f"{{{config.OPS_NAMESPACE}}}type") or nav.get("epub:type") or ""
    return config.TOC_NAV_TYPE in value.split()


def _nav_entries(archive, manifest):
    """Entries from the EPUB3 nav document; links are taken in reading order, nesting flattened."""
    nav_items = [item for item in manifest.values() if config.NAV_PROPERTY in item.properties]
    if not nav_items:
        return []
    nav_path = nav_items[0].path
    root = _parse_xhtml(_read_member(archive, nav_path), nav_path)
    toc_dir = posixpath.dirname(nav_path)
    entries = []
    for nav in _find_all(root, "nav"):
        if not _has_toc_type(nav):
            continue
        for link in _find_all(nav, "a"):
            if link.get("href"):
                entries.append(_toc_entry("".join(link.itertext()), link.get("href"), toc_dir, nav_path))
        break    # only the first table-of-contents nav is used
    logger.debug("nav document %s gave %d entries", nav_path, len(entries))
    return entries


def _find_ncx_path(opf, manifest):
    """The NCX file named by the spine, else the first manifest item of the NCX media type."""
    spine = _find_first(opf, "spine")
    toc_id = spine.get("toc") if spine is not None else None
    if toc_id in manifest:
        return manifest[toc_id].path
    for item in manifest.values():
        if item.media_type == config.NCX_MEDIA_TYPE:
            return item.path
    return None


def _ncx_entries(archive, opf, manifest):
    """Entries from the NCX file; nested navPoints are flattened in document order."""
    ncx_path = _find_ncx_path(opf, manifest)
    if ncx_path is None:
        return []
    root = _parse_xml(_read_member(archive, ncx_path), ncx_path)
    toc_dir = posixpath.dirname(ncx_path)
    entries = []
    for point in _find_all(root, "navPoint"):
        label, content = _find_first(point, "text"), _find_first(point, "content")
        if label is None or content is None or not content.get("src"):
            raise BookError("The table of contents has an entry without a title or a target.")
        entries.append(_toc_entry("".join(label.itertext()), content.get("src"), toc_dir, ncx_path))
    logger.debug("NCX file %s gave %d entries", ncx_path, len(entries))
    return entries


def _read_toc(archive, opf, manifest):
    """TOC entries from the nav document, else the NCX; no entries at all is an error."""
    entries = _nav_entries(archive, manifest) or _ncx_entries(archive, opf, manifest)
    if not entries:
        raise BookError("The book has no table of contents.")
    return entries


# --- Text blocks -------------------------------------------------------------

def _block_from_pieces(pieces, is_heading_tag):
    """Turn (text, inside_bold) pieces into a Block, or None if they hold no text.

    A block is a heading when it comes from a heading tag (h1 to h6), or when
    every non-whitespace piece of its text is bold.
    """
    text = _collapse_space("".join(piece for piece, _ in pieces))
    if not text:
        return None
    all_bold = all(bold for piece, bold in pieces if piece.strip())
    return Block(text, is_heading_tag or all_bold)


class _BlockCollector:
    """Walks one content document and collects its blocks and the block index of each id.

    One rule decides what a block is. Every element is either a container
    (config.CONTAINER_TAGS: p, headings, li, div, section, body and so on) or
    inline (span, b, a, ul, table and everything else). Text flows into the
    current run. A container ends the run, is walked on its own, and a new run
    starts after it. An inline element is transparent: its own text, its
    children and their tails flow into the run, even when it contains a
    container. Each run that holds non-space text is one block.
    Example: <div>lead <span>in <p>blk</p> out</span> end</div> gives the
    blocks "lead in", "blk" and "out end".

    An id maps to the index of the block that its run becomes, or to the next
    block when its run has no text. A <br> adds a space to the run.
    """

    def __init__(self):
        """Start with no blocks, no ids and an empty run."""
        self.blocks = []
        self.anchors = {}
        self._run = []    # (text, inside_bold) pieces of the run being built

    def collect(self, root):
        """Walk the whole document starting at its root element."""
        self._record_id(root)
        self._walk_container(root, in_bold=False, in_heading=False)

    def _record_id(self, node):
        """Map the id of node to the index of the block that starts at this point.

        The first definition of an id wins; later duplicates are logged and ignored.
        """
        element_id = node.get("id")
        if not element_id:
            return
        if element_id in self.anchors:
            logger.debug("duplicate id '%s' ignored", element_id)
        else:
            self.anchors[element_id] = len(self.blocks)

    def _flush(self, is_heading):
        """End the current run: it becomes a block if it holds text."""
        block = _block_from_pieces(self._run, is_heading)
        self._run = []
        if block is not None:
            self.blocks.append(block)

    def _walk_container(self, node, in_bold, in_heading):
        """Walk the content of a container; its last run ends with the container.

        Every run inside an h1-h6, however deeply nested in other containers, is a heading.
        """
        is_heading = in_heading or _local(node) in config.HEADING_TAGS
        self._walk_content(node, is_heading, in_bold)
        self._flush(is_heading)

    def _walk_content(self, node, is_heading, in_bold):
        """Add the text of node, its children and their tails to the runs."""
        if node.text:
            self._run.append((node.text, in_bold))
        for child in node:
            self._walk_child(child, is_heading, in_bold)
            if child.tail:
                self._run.append((child.tail, in_bold))

    def _walk_child(self, child, is_heading, in_bold):
        """Handle one child: a container ends the run; anything else flows into it."""
        name = _local(child)
        if name is None or name in config.IGNORED_TAGS:
            return
        if name in config.CONTAINER_TAGS:
            # The run before the container is closed first, so the container's id
            # points at the container's own first block, not at the run before it.
            self._flush(is_heading)
            self._record_id(child)
            self._walk_container(child, in_bold, is_heading)
            return
        self._record_id(child)
        if name in config.LINE_BREAK_TAGS:
            self._run.append((" ", in_bold))
        else:
            self._walk_content(child, is_heading, in_bold or name in config.BOLD_TAGS)


def _non_space_chars(texts):
    """Count the characters in the texts that are not whitespace."""
    return sum(len("".join(text.split())) for text in texts)


def _count_uncaptured_chars(root, blocks):
    """Non-space characters of body text that ended up in no block.

    Text in head, script and style is not book text and is not counted. A
    non-zero count means the walk missed some text of the page.
    """
    body = _find_first(root, config.BODY_TAG)
    scope = body if body is not None else root
    ignored = " or ".join(f"local-name()='{name}'" for name in sorted(config.IGNORED_TAGS))
    texts = scope.xpath(f"descendant-or-self::text()[not(ancestor::*[{ignored}])]")
    return _non_space_chars(texts) - _non_space_chars(block.text for block in blocks)


def extract_document(root):
    """Blocks, id positions and the uncaptured-text count of one parsed content document."""
    collector = _BlockCollector()
    collector.collect(root)
    return DocumentContent(collector.blocks, collector.anchors,
                           _count_uncaptured_chars(root, collector.blocks))


def _read_documents(archive, spine):
    """Read every spine document and join them into one global block list."""
    blocks, anchors, doc_starts = [], {}, {}
    for path in spine:
        content = extract_document(_parse_xhtml(_read_member(archive, path), path))
        offset = len(blocks)
        doc_starts.setdefault(path, offset)
        for element_id, local_index in content.anchors.items():
            anchors.setdefault((path, element_id), offset + local_index)
        blocks.extend(content.blocks)
        logger.debug("document %s: %d blocks, %d ids, starts at block %d, "
                     "%d non-space characters of body text are in no block",
                     path, len(content.blocks), len(content.anchors), offset, content.uncaptured_chars)
    return blocks, anchors, doc_starts


# --- Entry point ---------------------------------------------------------------

def _read_archive(archive):
    """Read every part of an open EPUB archive into a Book."""
    _check_sizes(archive)
    opf_path = _find_opf_path(archive)
    opf = _parse_xml(_read_member(archive, opf_path), opf_path)
    manifest = _parse_manifest(opf, posixpath.dirname(opf_path))
    spine = _parse_spine(opf, manifest)
    toc = _read_toc(archive, opf, manifest)
    blocks, anchors, doc_starts = _read_documents(archive, spine)
    logger.debug("book read: %d spine documents, %d blocks, %d TOC entries",
                 len(spine), len(blocks), len(toc))
    return Book(_metadata_text(opf, "title"), _metadata_text(opf, "creator"),
                spine, blocks, anchors, doc_starts, toc)


def read_book(path):
    """Read an EPUB file into a Book. Raises BookError for anything unusable."""
    try:
        with zipfile.ZipFile(path) as archive:
            return _read_archive(archive)
    except zipfile.BadZipFile as error:
        logger.debug("not a readable zip archive: %s", error)
        raise BookError("The file is not a valid EPUB (it is not a readable zip archive).") from error
