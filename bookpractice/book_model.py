"""The structures every book reader builds and the splitter reads: blocks, table-of-contents entries and the book."""
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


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


@dataclass
class Book:
    """Everything the splitter needs from a book file, with block positions counted across all pages."""
    title: Optional[str]
    author: Optional[str]
    spine: List[str]
    blocks: List[Block]
    anchors: Dict[Tuple[str, str], int]    # (document path, element id) -> global block index
    doc_starts: Dict[str, int]             # document path -> global index of its first block
    toc: List[TocEntry]
