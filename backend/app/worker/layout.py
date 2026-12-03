"""Line reconstruction from word boxes. Pure Python: no PDF, image or OCR library, so it is trivially testable.

Used for both sources of words (PDF text layer and Tesseract), so a result row such as
"Hemoglobin  13.2  g/dL  12.0 - 15.5" ends up on ONE line whichever way the page was read.

Decision for multi-column layouts: words are grouped into a row by vertical overlap alone, so cells of a table or of
side-by-side columns that sit at the same height stay on one line (what a lab result row needs). A wide horizontal
gap is kept visible as a double space instead of being dropped, so a later stage can still split the columns.
Pages of flowing two-column prose would be interleaved by this rule; lab reports are not such documents.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

MIN_VERTICAL_OVERLAP = 0.5  # share of the smaller box height two boxes must overlap by to count as one row
WIDE_GAP_FACTOR = 1.5  # a gap wider than this many line heights is written as two spaces
COLUMN_SEPARATOR = "  "


@dataclass(frozen=True)
class Word:
    """One word with its box in page units (top-left origin) and, for OCR, its confidence (0-100)."""

    text: str
    left: float
    top: float
    right: float
    bottom: float
    confidence: float | None = None

    @property
    def height(self) -> float:
        return self.bottom - self.top


@dataclass(frozen=True)
class Line:
    """One reconstructed line: its text, position, word count and mean word confidence (None for text-layer lines)."""

    text: str
    top: float
    left: float
    word_count: int
    confidence: float | None = None


@dataclass
class Row:
    """Words collected so far for one line, with the row's mean top/bottom used as the vertical reference."""

    words: list[Word] = field(default_factory=list)

    @property
    def top(self) -> float:
        return sum(word.top for word in self.words) / len(self.words)

    @property
    def bottom(self) -> float:
        return sum(word.bottom for word in self.words) / len(self.words)


def vertical_overlap(row: Row, word: Word) -> float:
    """Height of the vertical range shared by the row and the word (negative when they do not touch)."""
    return min(row.bottom, word.bottom) - max(row.top, word.top)


def belongs_to_row(row: Row, word: Word) -> bool:
    """True when the word overlaps the row by at least half of the smaller of the two heights."""
    smaller = min(row.bottom - row.top, word.height)
    return smaller > 0 and vertical_overlap(row, word) >= MIN_VERTICAL_OVERLAP * smaller


def group_into_rows(words: Sequence[Word]) -> list[Row]:
    """Group words into rows: sorted by vertical centre, each word joins the current row or starts a new one."""
    rows: list[Row] = []
    for word in sorted(words, key=lambda item: (item.top + item.bottom) / 2):
        if rows and belongs_to_row(rows[-1], word):
            rows[-1].words.append(word)
        else:
            rows.append(Row([word]))
    return rows


def mean_confidence(words: Sequence[Word]) -> float | None:
    """Mean of the known word confidences; None when no word has one."""
    known = [word.confidence for word in words if word.confidence is not None]
    return sum(known) / len(known) if known else None


def join_words(words: Sequence[Word]) -> str:
    """Join left-to-right words with one space, or two where the horizontal gap is wide."""
    height = sum(word.height for word in words) / len(words)
    text = words[0].text
    for previous, current in zip(words, words[1:], strict=False):
        wide = current.left - previous.right > WIDE_GAP_FACTOR * height
        text += (COLUMN_SEPARATOR if wide else " ") + current.text
    return text


def build_line(row: Row) -> Line:
    """Turn one row into a Line (words ordered by x)."""
    words = sorted(row.words, key=lambda item: item.left)
    return Line(
        text=join_words(words),
        top=row.top,
        left=words[0].left,
        word_count=len(words),
        confidence=mean_confidence(words),
    )


def reconstruct_lines(words: Sequence[Word]) -> list[Line]:
    """Reconstruct reading-order lines (top to bottom, words left to right) from word boxes."""
    usable = [word for word in words if word.text.strip()]
    return [build_line(row) for row in sorted(group_into_rows(usable), key=lambda row: row.top)]
