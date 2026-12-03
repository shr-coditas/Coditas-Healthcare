"""M2-AC3: layout reconstruction keeps a result row on ONE line for all 3 synthetic layouts.

Measured, not assumed: for each layout the share of ground-truth rows (the manually verified `.truth.json`) that
appear whole on a single reconstructed line. The spec target is >= 95 % on clean documents.
"""

import random

import pymupdf
import pytest

from app.worker.layout import Word, reconstruct_lines
from app.worker.pages import extract_text_layer
from tests.support import extraction_docs as docs

TARGET = 0.95


def reconstructed_lines(layout: str, page: int) -> list[str]:
    with pymupdf.open(docs.source_pdf(layout, page)) as doc:
        return [docs.normalise(line.text) for line in reconstruct_lines(extract_text_layer(doc[0]))]


def single_line_rate(layout: str) -> tuple[int, int]:
    """(rows found whole on one line, rows expected) over both synthetic patients of a layout."""
    found = expected = 0
    for page in (1, 2):
        lines = reconstructed_lines(layout, page)
        for row in docs.truth_snippets(layout, page):
            expected += 1
            found += any(row in line for line in lines)
    return found, expected


@pytest.mark.parametrize("layout", docs.LAYOUTS)
def test_m2_ac3_result_rows_stay_on_one_line_in_each_layout(layout: str) -> None:
    found, expected = single_line_rate(layout)
    print(f"AC3 measured {layout}: {found}/{expected} = {found / expected:.0%} of ground-truth rows on a single line")
    assert expected == 16
    assert found / expected >= TARGET


def test_m2_ac3_overall_rate_over_all_three_layouts() -> None:
    results = [single_line_rate(layout) for layout in docs.LAYOUTS]
    found, expected = sum(r[0] for r in results), sum(r[1] for r in results)
    print(f"AC3 measured overall: {found}/{expected} = {found / expected:.0%}")
    assert found / expected >= TARGET


def test_m2_ac3_a_table_row_is_one_line_with_columns_kept_apart() -> None:
    """Cells of one table row sit at the same height: one line, wide gaps shown as two spaces."""
    words = [
        Word("Hemoglobin", 72, 300, 130, 312),
        Word("13.2", 200, 300.5, 225, 312.5),
        Word("g/dL", 300, 300, 325, 312),
        Word("12.0-15.5", 400, 299.5, 450, 311.5),
    ]
    (line,) = reconstruct_lines(words)
    assert line.text == "Hemoglobin  13.2  g/dL  12.0-15.5"
    assert line.word_count == 4


def test_m2_ac3_two_columns_side_by_side_stay_row_aligned() -> None:
    left = [Word("Sodium", 72, 100, 110, 112), Word("Potassium", 72, 120, 130, 132)]
    right = [Word("140", 320, 100.5, 340, 112.5), Word("4.1", 320, 120.5, 340, 132.5)]
    lines = reconstruct_lines([*right, *left])
    assert [docs.normalise(line.text) for line in lines] == ["Sodium 140", "Potassium 4.1"]


def test_m2_ac3_lines_are_ordered_top_to_bottom_and_words_left_to_right_whatever_the_input_order() -> None:
    words = [
        Word(text, 10 + index * 40, 20 * row, 40 + index * 40, 20 * row + 12)
        for row in range(1, 6)
        for index, text in enumerate(["a", "b", "c"])
    ]
    random.Random(1).shuffle(words)
    lines = reconstruct_lines(words)
    assert [line.text for line in lines] == ["a b c"] * 5
    assert [line.top for line in lines] == sorted(line.top for line in lines)


def test_m2_ac3_adjacent_lines_are_not_merged() -> None:
    lines = reconstruct_lines([Word("first", 10, 100, 50, 112), Word("second", 10, 113, 60, 125)])
    assert [line.text for line in lines] == ["first", "second"]


def test_m2_ac3_blank_and_empty_input() -> None:
    assert reconstruct_lines([]) == []
    assert reconstruct_lines([Word("  ", 0, 0, 5, 5)]) == []


def test_m2_ac3_line_confidence_is_the_mean_of_word_confidences() -> None:
    words = [Word("a", 0, 0, 10, 10, 90.0), Word("b", 20, 0, 30, 10, 70.0), Word("c", 40, 0, 50, 10)]
    (line,) = reconstruct_lines(words)
    assert line.confidence == 80.0
    (plain,) = reconstruct_lines([Word("a", 0, 0, 10, 10)])
    assert plain.confidence is None
