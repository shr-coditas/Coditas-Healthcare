"""M1-AC6: originals are reachable only through the audited endpoint; nothing serves the storage directory."""

import uuid
from pathlib import Path

import pytest
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles

from app.core.config import PROJECT_ROOT, Settings
from app.main import app
from tests.support import documents
from tests.support.api_env import ApiEnv, audit_actions, files_under, post_file, table_rows


def test_m1_ac6_no_static_route_serves_originals() -> None:
    mounts = [route for route in app.routes if isinstance(route, Mount)]
    assert not any(isinstance(getattr(route, "app", None), StaticFiles) for route in mounts)
    assert mounts == []


@pytest.mark.db
def test_m1_ac6_guessing_storage_urls_gives_404(api_env: ApiEnv) -> None:
    assert post_file(api_env.client, documents.pdf_bytes()).status_code == 202
    [stored] = files_under(api_env.settings.originals_dir)
    for url in (f"/storage/originals/{stored.name}", f"/originals/{stored.name}", f"/static/{stored.name}"):
        assert api_env.client.get(url).status_code == 404


@pytest.mark.db
@pytest.mark.parametrize(
    ("data", "content_type", "extension"),
    [
        pytest.param(documents.pdf_bytes(), "application/pdf", "pdf", id="pdf"),
        pytest.param(documents.real_jpeg(), "image/jpeg", "jpg", id="jpeg"),
        pytest.param(documents.real_png(), "image/png", "png", id="png"),
    ],
)
def test_m1_ac6_original_endpoint_is_audited(api_env: ApiEnv, data: bytes, content_type: str, extension: str) -> None:
    created = post_file(api_env.client, data, name="client-name.pdf", content_type="text/plain").json()
    response = api_env.client.get(f"/documents/{created['id']}/original")
    assert response.status_code == 200
    assert response.content == data
    assert response.headers["content-type"] == content_type
    assert response.headers["content-disposition"] == f'attachment; filename="{created["label"]}.{extension}"'
    assert "client-name" not in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store"
    assert audit_actions(api_env.engine) == ["document_uploaded", "original_accessed"]
    audit = table_rows(api_env.engine, "audit_log")[1]
    assert (audit["target_type"], str(audit["target_id"]), audit["actor"]) == ("document", created["id"], "local-user")


@pytest.mark.db
@pytest.mark.parametrize("raw_id", [str(uuid.uuid4()), "not-a-uuid"])
def test_m1_ac6_unknown_id_is_404_without_audit_row(api_env: ApiEnv, raw_id: str) -> None:
    response = api_env.client.get(f"/documents/{raw_id}/original")
    assert response.status_code == 404
    assert response.json() == {"error": "not_found"}
    assert table_rows(api_env.engine, "audit_log") == []


@pytest.mark.db
def test_m1_ac6_each_download_adds_one_audit_row(api_env: ApiEnv) -> None:
    created = post_file(api_env.client, documents.pdf_bytes()).json()
    for _ in range(2):
        assert api_env.client.get(f"/documents/{created['id']}/original").status_code == 200
    assert audit_actions(api_env.engine).count("original_accessed") == 2


@pytest.mark.db
def test_m1_ac6_missing_file_is_500_and_not_audited_as_accessed(api_env: ApiEnv) -> None:
    created = post_file(api_env.client, documents.pdf_bytes()).json()
    [stored] = files_under(api_env.settings.originals_dir)
    stored.unlink()
    response = api_env.client.get(f"/documents/{created['id']}/original")
    assert (response.status_code, response.json()) == (500, {"error": "internal_error"})
    assert "original_accessed" not in audit_actions(api_env.engine)


def test_m1_ac6_storage_outside_served_paths(tmp_path: Path) -> None:
    default = Settings().storage_dir.resolve()
    assert not default.is_relative_to((PROJECT_ROOT / "frontend").resolve())
    assert default.is_relative_to(PROJECT_ROOT.resolve())
    assert Settings().originals_dir.is_relative_to(default)
    gitignore = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "storage/" in gitignore
