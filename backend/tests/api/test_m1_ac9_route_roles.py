"""M1-AC9 (route side): the upload route does no parsing, and a second upload simply queues behind the first."""

import subprocess
import sys
from pathlib import Path

import pytest

from tests.support import documents
from tests.support.api_env import ApiEnv, post_file, table_rows

BACKEND_DIR = Path(__file__).resolve().parents[2]
PARSERS = ("fitz", "pymupdf", "PIL")


def test_m1_ac9_route_does_no_parsing() -> None:
    """Importing the whole app in a fresh interpreter must not load PyMuPDF or Pillow: parsing is the worker job."""
    code = (
        "import sys, app.main, app.api.documents, app.pipeline.upload;"
        f"print([name for name in {PARSERS!r} if name in sys.modules])"
    )
    done = subprocess.run([sys.executable, "-c", code], cwd=BACKEND_DIR, capture_output=True, text=True, check=True)
    assert done.stdout.strip() == "[]"


@pytest.mark.db
def test_m1_ac9_second_upload_queues(api_env: ApiEnv) -> None:
    assert post_file(api_env.client, documents.pdf_bytes(1)).status_code == 202
    assert post_file(api_env.client, documents.pdf_bytes(2)).status_code == 202
    runs = table_rows(api_env.engine, "processing_runs")
    assert [run["status"] for run in runs] == ["queued", "queued"]
    assert all(run["started_at"] is None and run["current_stage"] is None for run in runs)  # M1 has no consumer
    statuses = {item["status"] for item in api_env.client.get("/documents").json()["items"]}
    assert statuses == {"queued"}
