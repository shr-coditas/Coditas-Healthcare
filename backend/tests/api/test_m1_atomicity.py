"""M1 atomicity: file and DB rows succeed or fail together; nothing is left behind (ADR-06 "file first, DB second")."""

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.pipeline import upload
from tests.support import documents
from tests.support.api_env import ApiEnv, files_under, post_file, table_rows

pytestmark = pytest.mark.db

CANARY_ERROR = "CANARY-db-error-text-Jane-Doe"


def assert_nothing_persisted(env: ApiEnv) -> None:
    """No rows in any M1 table, no stored original, no temp file."""
    for table in ("documents", "processing_runs", "audit_log"):
        assert table_rows(env.engine, table) == [], table
    assert files_under(env.settings.originals_dir) == []
    assert files_under(env.settings.upload_tmp_dir) == []


def test_m1_atomicity_failed_insert_leaves_no_file(api_env: ApiEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    seen_files: list[int] = []

    def failing_insert(session: object, new: object) -> None:
        seen_files.append(len(files_under(api_env.settings.originals_dir)))
        raise SQLAlchemyError(CANARY_ERROR)

    monkeypatch.setattr(upload, "add_document_with_run", failing_insert)
    response = post_file(api_env.client, documents.pdf_bytes())
    assert seen_files == [1], "the file must already be stored when the insert fails (that is the case under test)"
    assert (response.status_code, response.json()) == (500, {"error": "internal_error"})
    assert CANARY_ERROR not in response.text
    assert_nothing_persisted(api_env)


def test_m1_atomicity_failure_after_the_document_row_rolls_everything_back(
    api_env: ApiEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The documents row is flushed, then the run row fails (unserialisable snapshot): all rows and the file go."""
    monkeypatch.setattr(upload, "build_config_snapshot", lambda limits: {"broken": object()})
    response = post_file(api_env.client, documents.pdf_bytes())
    assert (response.status_code, response.json()) == (500, {"error": "internal_error"})
    assert_nothing_persisted(api_env)


def test_m1_atomicity_audit_failure_on_rejection_fails_closed(api_env: ApiEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    def failing_audit(session: object, detail: object) -> None:
        raise SQLAlchemyError(CANARY_ERROR)

    monkeypatch.setattr(upload, "record_rejection", failing_audit)
    response = post_file(api_env.client, b"MZ" + b"\x00" * 64)
    assert (response.status_code, response.json()) == (500, {"error": "internal_error"})
    assert_nothing_persisted(api_env)


def test_m1_atomicity_unexpected_error_in_intake_still_removes_the_temp_file(
    api_env: ApiEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(*args: object, **kwargs: object) -> None:
        raise RuntimeError(CANARY_ERROR)

    monkeypatch.setattr(upload, "check_in_worker", explode)
    with pytest.raises(RuntimeError):
        post_file(api_env.client, documents.pdf_bytes())
    assert_nothing_persisted(api_env)


def test_m1_atomicity_successful_upload_leaves_one_file_three_rows(api_env: ApiEnv) -> None:
    assert post_file(api_env.client, documents.pdf_bytes()).status_code == 202
    assert len(files_under(api_env.settings.originals_dir)) == 1
    assert files_under(api_env.settings.upload_tmp_dir) == []
    assert [len(table_rows(api_env.engine, t)) for t in ("documents", "processing_runs", "audit_log")] == [1, 1, 1]
