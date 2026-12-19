"""Turns the blocks and table of contents of a book into sections, chapters and key lessons."""
import logging
from dataclasses import dataclass
from typing import List, Optional

from bookpractice import config
from bookpractice.epub_reader import Block, Book, TocEntry

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResolvedEntry:
    """A TOC entry with the global block position it points to.

    position is None when the entry cannot be located; problem then says why.
    """
    entry: TocEntry
    position: Optional[int]
    problem: Optional[str]


@dataclass(frozen=True)
class Section:
    """A run of blocks that one TOC position (or several equal ones) starts."""
    title: str
    subtitle: Optional[str]
    start: int
    end: int


@dataclass(frozen=True)
class SkippedSection:
    """A section left out of the chapters, with the reason."""
    title: str
    reason: str


@dataclass(frozen=True)
class Chapter:
    """One chapter: its title, its text blocks and its key-lesson blocks (possibly none)."""
    number: int
    title: str
    subtitle: Optional[str]
    text_blocks: List[Block]
    key_lesson_blocks: List[Block]

    @property
    def word_count(self):
        """Words in the chapter text, not counting the key lessons."""
        return sum(len(block.text.split()) for block in self.text_blocks)


def normalize_text(text):
    """Lowercase; keep letters, digits and spaces; collapse runs of spaces.

    Used to compare titles and headings without caring about case or punctuation.
    """
    kept = "".join(ch if ch.isalnum() else (" " if ch.isspace() else "") for ch in text.lower())
    return " ".join(kept.split())


# --- TOC -> positions --------------------------------------------------------

def _resolve_entry(book, entry):
    """Find the block position of one TOC entry, or say why it cannot be found."""
    if entry.path not in book.doc_starts:
        return ResolvedEntry(entry, None, f"its file {entry.path} is not in the book's reading order")
    if entry.anchor is None:
        return ResolvedEntry(entry, book.doc_starts[entry.path], None)
    position = book.anchors.get((entry.path, entry.anchor))
    if position is None:
        return ResolvedEntry(entry, None, f"its anchor #{entry.anchor} does not exist in {entry.path}")
    return ResolvedEntry(entry, position, None)


def resolve_toc(book):
    """Find the block position of every TOC entry, keeping TOC order."""
    resolved = []
    for entry in book.toc:
        result = _resolve_entry(book, entry)
        logger.debug("TOC entry %r -> %s#%s -> position %s (%s)", entry.title, entry.path,
                     entry.anchor, result.position, result.problem or "ok")
        resolved.append(result)
    return resolved


# --- positions -> sections ---------------------------------------------------

def _group_by_position(entries):
    """Group neighbouring entries that point to the same position."""
    groups = []
    for item in entries:
        if groups and groups[-1][0].position == item.position:
            groups[-1].append(item)
        else:
            groups.append([item])
    return groups


def build_sections(book, resolved):
    """Cut the book into sections at the TOC positions.

    Entries at the same position are merged: the first title is the title and
    the others become the subtitle. Blocks before the first section are dropped.
    """
    located = [item for item in resolved if item.position is not None]
    groups = _group_by_position(located)
    dropped = groups[0][0].position if groups else len(book.blocks)
    logger.debug("%d blocks before the first section are dropped", dropped)
    sections = []
    for index, group in enumerate(groups):
        start = group[0].position
        following = groups[index + 1][0].position if index + 1 < len(groups) else len(book.blocks)
        rest = [item.entry.title for item in group[1:]]
        section = Section(group[0].entry.title, config.SUBTITLE_SEPARATOR.join(rest) or None,
                          start, max(start, following))
        if rest:
            logger.debug("merged %d TOC entries at position %d into %r", len(group), start, section.title)
        sections.append(section)
    return sections


# --- sections -> chapters ----------------------------------------------------

def is_skipped_title(title):
    """True for front and back matter such as the index or the acknowledgments."""
    normalized = normalize_text(title)
    return (normalized in config.SKIPPED_SECTION_TITLES
            or normalized.startswith(config.SKIPPED_SECTION_PREFIXES))


def split_key_lessons(blocks):
    """Split a chapter into (text, key lessons) at its first key-lessons heading.

    Only a block that looks like a heading counts, so a normal paragraph that
    happens to say "key lessons" does not split the chapter.
    """
    for index, block in enumerate(blocks):
        if block.is_heading and normalize_text(block.text) in config.KEY_LESSON_HEADINGS:
            logger.debug("key lessons start at chapter block %d of %d", index, len(blocks))
            return blocks[:index], blocks[index:]
    logger.debug("no key-lessons heading in this chapter")
    return blocks, []


def build_chapters(book, sections):
    """Separate chapters from front and back matter. Chapters are numbered 1..n."""
    chapters, skipped = [], []
    for section in sections:
        if is_skipped_title(section.title):
            logger.debug("skipped section %r: %s", section.title, config.SKIP_REASON_MATTER)
            skipped.append(SkippedSection(section.title, config.SKIP_REASON_MATTER))
            continue
        text, lessons = split_key_lessons(book.blocks[section.start:section.end])
        chapter = Chapter(len(chapters) + 1, section.title, section.subtitle, text, lessons)
        logger.debug("chapter %d %r: %d text blocks, %d key-lesson blocks, %d words",
                     chapter.number, chapter.title, len(text), len(lessons), chapter.word_count)
        chapters.append(chapter)
    return chapters, skipped
