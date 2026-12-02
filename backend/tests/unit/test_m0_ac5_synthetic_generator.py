"""M0-AC5: >= 6 PDFs, each with .truth.json and .phi.json; generation is deterministic (seeded)."""

import json
from pathlib import Path

import pytest
from tools.make_synthetic import generate


@pytest.fixture(scope="module")
def two_runs(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path, list[str]]:
    """Generate the dataset twice into separate folders."""
    first, second = tmp_path_factory.mktemp("a"), tmp_path_factory.mktemp("b")
    ids = generate(first)
    generate(second)
    return first, second, ids


def test_m0_ac5_at_least_six_documents_with_truth_and_phi(two_runs: tuple[Path, Path, list[str]]) -> None:
    folder, _, ids = two_runs
    assert len(ids) >= 6
    for doc_id in ids:
        for suffix in (".pdf", ".truth.json", ".phi.json", ".meta.json"):
            assert (folder / f"{doc_id}{suffix}").stat().st_size > 0


def test_m0_ac5_generation_is_byte_identical(two_runs: tuple[Path, Path, list[str]]) -> None:
    first, second, _ = two_runs
    for path in first.iterdir():
        assert path.read_bytes() == (second / path.name).read_bytes(), path.name


def load(folder: Path, doc_id: str, suffix: str) -> object:
    """Read one generated JSON file."""
    return json.loads((folder / f"{doc_id}{suffix}").read_text(encoding="utf-8"))


def test_m0_ac5_truth_follows_value_rules(two_runs: tuple[Path, Path, list[str]]) -> None:
    folder, _, ids = two_runs
    for doc_id in ids:
        truth = load(folder, doc_id, ".truth.json")
        assert truth["schema_version"] == "1.1" and "confidence" not in json.dumps(truth)  # type: ignore[index]
        for row in truth["results"]:  # type: ignore[index]
            value = row["value"]
            assert (value["numeric"] is None) == (value["kind"] == "qualitative")
            if value["numeric"] is not None:
                assert float(value["raw"]) == value["numeric"]
            assert row["provenance"]["page"] == 1 and value["raw"] in row["provenance"]["snippet"]


def test_m0_ac5_phi_canaries_cover_core_categories(two_runs: tuple[Path, Path, list[str]]) -> None:
    folder, _, ids = two_runs
    for doc_id in ids:
        categories = {item["category"] for item in load(folder, doc_id, ".phi.json")}  # type: ignore[attr-defined]
        assert {"PERSON", "DATE_OF_BIRTH", "MRN", "ADDRESS", "PHONE", "DATE"} <= categories


def test_m0_ac5_header_dates_are_redacted_evidence_only(two_runs: tuple[Path, Path, list[str]]) -> None:
    folder, _, ids = two_runs
    for doc_id in ids:
        report = load(folder, doc_id, ".truth.json")["report"]  # type: ignore[index]
        for field in ("collection_date", "report_date"):
            snippet = report[field]["provenance"]["snippet"]
            assert "[DATE]" in snippet and report[field]["raw"] not in snippet
