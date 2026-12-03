"""M1-AC5: the same bytes uploaded again are accepted, with a `duplicate_of` hint to the earliest copy (Q12)."""

import pytest

from tests.support import documents
from tests.support.api_env import ApiEnv, files_under, post_file, table_rows

pytestmark = pytest.mark.db


def test_m1_ac5_duplicate_gets_hint(api_env: ApiEnv) -> None:
    data = documents.pdf_bytes(2)
    first = post_file(api_env.client, data)
    second = post_file(api_env.client, data)
    third = post_file(api_env.client, data)
    assert [r.status_code for r in (first, second, third)] == [202, 202, 202]
    assert first.json()["duplicate_of"] is None
    assert second.json()["duplicate_of"] == first.json()["id"]
    assert third.json()["duplicate_of"] == first.json()["id"]  # always the EARLIEST, not the previous one
    assert len(table_rows(api_env.engine, "documents")) == 3
    assert len(files_under(api_env.settings.originals_dir)) == 3


def test_m1_ac5_same_content_different_name(api_env: ApiEnv) -> None:
    data = documents.real_png()
    first = post_file(api_env.client, data, name="a.png")
    second = post_file(api_env.client, data, name="completely-different.jpg", content_type="image/jpeg")
    assert second.status_code == 202
    assert second.json()["duplicate_of"] == first.json()["id"]


def test_m1_ac5_hint_is_shown_by_list_and_detail_and_different_bytes_are_not_duplicates(api_env: ApiEnv) -> None:
    same, different = documents.pdf_bytes(1), documents.pdf_bytes(2)
    first = post_file(api_env.client, same).json()
    second = post_file(api_env.client, same).json()
    other = post_file(api_env.client, different).json()
    items = {item["id"]: item for item in api_env.client.get("/documents").json()["items"]}
    assert items[first["id"]]["duplicate_of"] is None
    assert items[second["id"]]["duplicate_of"] == first["id"]
    assert items[other["id"]]["duplicate_of"] is None
    assert api_env.client.get(f"/documents/{second['id']}").json()["duplicate_of"] == first["id"]
