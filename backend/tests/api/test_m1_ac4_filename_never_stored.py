"""M1-AC4: the client's file name is never stored or logged, and hostile names are inert (R-11 for PDF metadata)."""

import logging
from pathlib import Path

import pymupdf
import pytest

from app.worker.intake import check_file
from tests.support import documents
from tests.support.api_env import (
    ApiEnv,
    assert_no_canaries,
    database_dump,
    files_under,
    log_text,
    post_file,
    response_text,
    storage_listing,
)

pytestmark = pytest.mark.db

CANARY_NAME = "CANARY-Jane-Doe-MRN123456"


def test_m1_ac4_filename_canary_absent(api_env: ApiEnv, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    client = api_env.client
    responses = [
        post_file(client, documents.pdf_bytes(), name=f"{CANARY_NAME}.pdf", content_type=f"application/{CANARY_NAME}"),
        post_file(client, b"MZ" + b"\x00" * 100, name=f"{CANARY_NAME}-rejected.pdf"),
    ]
    created = responses[0].json()
    responses += [client.get("/documents"), client.get(f"/documents/{created['id']}")]
    responses.append(client.get(f"/documents/{created['id']}/original"))
    assert [r.status_code for r in responses] == [202, 415, 200, 200, 200]
    assert_no_canaries(
        [CANARY_NAME],
        database=database_dump(api_env.engine),
        logs=log_text(caplog.records),
        responses="\n".join(response_text(r) for r in responses),
        storage_paths=storage_listing(api_env.settings),
    )


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("../../x.pdf", id="unix-traversal"),
        pytest.param("..\\..\\x.pdf", id="windows-traversal"),
        pytest.param("/etc/passwd", id="absolute-unix"),
        pytest.param("C:\\Windows\\x.pdf", id="absolute-windows"),
        pytest.param("CON", id="reserved-device-name"),
        pytest.param("a\x00b.pdf", id="nul-byte"),
        pytest.param("x" * 10_000 + ".pdf", id="very-long"),
    ],
)
def test_m1_ac4_path_traversal_names_inert(api_env: ApiEnv, tmp_path: Path, name: str) -> None:
    good = post_file(api_env.client, documents.pdf_bytes(), name=name)
    bad = post_file(api_env.client, b"not a document at all", name=name)
    assert good.status_code == 202
    assert bad.status_code == 415
    everything = [path for path in tmp_path.rglob("*") if path.is_file()]
    assert everything == files_under(api_env.settings.originals_dir)
    assert len(everything) == 1
    assert everything[0].parent == api_env.settings.originals_dir


def test_m1_ac4_pdf_metadata_not_read(api_env: ApiEnv, caplog: pytest.LogCaptureFixture, tmp_path: Path) -> None:
    canary = "CANARY-Metadata-John-Roe-SSN-000-00-0000"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Synthetic page 1")
    doc.set_metadata({"title": canary, "author": canary, "subject": canary, "keywords": canary})
    doc.set_xml_metadata(f"<x:xmpmeta xmlns:x='adobe:ns:meta/'><note>{canary}</note></x:xmpmeta>")
    data = doc.tobytes()
    assert canary.encode() in data  # the fixture really carries the canary

    path = tmp_path / "with-metadata.pdf"
    path.write_bytes(data)
    limits = {"max_pdf_pages": 15, "max_image_pixels": 25_000_000}
    assert canary not in str(check_file(str(path), "pdf", limits))

    caplog.set_level(logging.DEBUG)
    response = post_file(api_env.client, data)
    assert response.status_code == 202
    assert_no_canaries(
        [canary],
        database=database_dump(api_env.engine),
        logs=log_text(caplog.records),
        responses=response_text(response) + response_text(api_env.client.get("/documents")),
    )
