"""M1-AC1: a valid PDF/JPG/JPEG/PNG is accepted (202) and recorded; the original is stored byte-identical."""

import hashlib
import re
import uuid

import pytest

from tests.support import documents
from tests.support.api_env import ApiEnv, audit_actions, files_under, post_file, table_rows

pytestmark = pytest.mark.db

PRIVATE_KEYS = {"sha256", "storage_key"}


def test_m1_ac1_accepts_valid_pdf(api_env: ApiEnv) -> None:
    response = post_file(api_env.client, documents.pdf_bytes(3))
    assert response.status_code == 202
    body = response.json()
    assert body["file_type"] == "pdf"
    assert body["page_count"] == 3
    assert body["status"] == "queued"
    assert body["duplicate_of"] is None
    assert re.fullmatch(r"doc-[0-9a-f]{6}", body["label"])
    assert PRIVATE_KEYS.isdisjoint(body)

    [document] = table_rows(api_env.engine, "documents")
    assert str(document["id"]) == body["id"]
    assert (document["file_type"], document["page_count"]) == ("pdf", 3)
    [run] = table_rows(api_env.engine, "processing_runs")
    assert (run["document_id"], run["status"]) == (document["id"], "queued")
    [audit] = table_rows(api_env.engine, "audit_log")
    assert audit["action"] == "document_uploaded"
    assert (audit["target_type"], audit["target_id"]) == ("document", document["id"])
    assert audit["actor"] == "local-user"


@pytest.mark.parametrize(
    ("name", "data", "expected_type"),
    [
        pytest.param("scan.jpg", documents.real_jpeg(), "jpeg", id="jpg"),
        pytest.param("scan.jpeg", documents.real_jpeg(), "jpeg", id="jpeg"),
        pytest.param("scan.png", documents.real_png(), "png", id="png"),
    ],
)
def test_m1_ac1_accepts_jpeg_jpg_png(api_env: ApiEnv, name: str, data: bytes, expected_type: str) -> None:
    response = post_file(api_env.client, data, name=name, content_type="application/octet-stream")
    assert response.status_code == 202
    assert response.json()["file_type"] == expected_type
    assert response.json()["page_count"] == 1


def test_m1_ac1_original_stored_with_sha256(api_env: ApiEnv) -> None:
    data = documents.pdf_bytes(2)
    assert post_file(api_env.client, data).status_code == 202
    [document] = table_rows(api_env.engine, "documents")
    [stored] = files_under(api_env.settings.originals_dir)
    assert stored.read_bytes() == data
    assert stored.name == document["storage_key"]
    uuid.UUID(stored.name)
    assert document["sha256"] == hashlib.sha256(data).hexdigest()
    assert document["size_bytes"] == len(data)
    assert files_under(api_env.settings.upload_tmp_dir) == []


def test_m1_ac1_config_snapshot_has_limits_and_git_sha(api_env: ApiEnv) -> None:
    assert post_file(api_env.client, documents.pdf_bytes()).status_code == 202
    [run] = table_rows(api_env.engine, "processing_runs")
    snapshot = run["config_snapshot"]
    assert set(snapshot) == {"git_sha", "limits"}
    assert snapshot["limits"]["max_upload_bytes"] == api_env.settings.max_upload_bytes
    assert snapshot["limits"]["max_pdf_pages"] == 15


def test_m1_ac1_list_and_detail_show_the_document(api_env: ApiEnv) -> None:
    created = post_file(api_env.client, documents.pdf_bytes()).json()
    listing = api_env.client.get("/documents")
    assert listing.status_code == 200
    [item] = listing.json()["items"]
    assert item == created
    assert PRIVATE_KEYS.isdisjoint(item)
    detail = api_env.client.get(f"/documents/{created['id']}")
    assert detail.status_code == 200
    assert detail.json() == created
    assert audit_actions(api_env.engine) == ["document_uploaded"]


def test_m1_ac1_list_is_newest_first_and_empty_list_is_ok(api_env: ApiEnv) -> None:
    assert api_env.client.get("/documents").json() == {"items": []}
    first = post_file(api_env.client, documents.pdf_bytes(1)).json()
    second = post_file(api_env.client, documents.pdf_bytes(2)).json()
    ids = [item["id"] for item in api_env.client.get("/documents").json()["items"]]
    assert ids == [second["id"], first["id"]]


@pytest.mark.parametrize("raw_id", [str(uuid.uuid4()), "not-a-uuid", "123"])
def test_m1_ac1_unknown_or_malformed_id_is_404(api_env: ApiEnv, raw_id: str) -> None:
    response = api_env.client.get(f"/documents/{raw_id}")
    assert response.status_code == 404
    assert response.json() == {"error": "not_found"}
