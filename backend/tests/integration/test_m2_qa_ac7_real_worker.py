"""M2-AC7 with the REAL supervisor, REAL worker and REAL Tesseract (QA): no document text anywhere outside the worker.

Canary strings (fake name, MRN, DOB-like and accession tokens) are printed on a synthetic page as a text layer, as a
scanned PDF and as a PNG. After the run the tests search for them in: every database table, captured logs (records,
the app's own JSON log rendering, the test's stdout/stderr), every API response, the storage directory and the worker's
temporary directory (redirected to a private folder so nothing else can be mistaken for the worker's files).

Before each run the test proves the canaries really ARE readable by the extraction (so the scans look at something).
"""

import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from app.core.logging import SafeJsonFormatter
from app.worker.extract import Limits, extract_pages
from tests.support import extraction_docs as docs
from tests.support import qa_docs as qa
from tests.support.api_env import (
    ApiEnv,
    assert_no_canaries,
    assert_no_canaries_in_db,
    files_under,
    log_text,
    response_text,
    storage_listing,
)
from tests.support.extraction_docs import needs_tesseract
from tests.support.qa_env import process_real, queue_typed, real_settings
from tests.support.supervisor_env import run_row

pytestmark = [pytest.mark.db, pytest.mark.ocr, needs_tesseract]

# kind -> (builder, file type, does the run need Tesseract)
KINDS: dict[str, tuple[Callable[[], bytes], str, bool]] = {
    "text_layer_pdf": (qa.canary_text_pdf, "pdf", False),
    "scanned_pdf": (qa.canary_scanned_pdf, "pdf", True),
    "png": (lambda: docs.png_bytes(qa.canary_image()), "png", True),
}
READABLE = ("ZORBLAXINE", "QUINTELLO", "7734129")  # what OCR must read for the test to mean something


class DirWatcher(threading.Thread):
    """Lists a directory every 20 ms while a run is going: every file name seen and whether any held a canary."""

    def __init__(self, root: Path) -> None:
        super().__init__(daemon=True)
        self.root = root
        self.stop_event = threading.Event()
        self.names: set[str] = set()
        self.with_canary: set[str] = set()

    def run(self) -> None:
        while not self.stop_event.is_set():
            for path in list(self.root.iterdir()):
                self.names.add(path.name)
                try:
                    blob = path.read_bytes()
                except OSError:
                    continue
                if any(token.encode() in blob for token in qa.CANARY_TOKENS):
                    self.with_canary.add(path.name)
            time.sleep(0.02)

    def finish(self) -> None:
        self.stop_event.set()
        self.join()


def api_responses(env: ApiEnv, document_id: object, run_id: object) -> str:
    """Every API response that describes this document/run, as one text blob."""
    paths = ["/documents", f"/documents/{document_id}", f"/runs/{run_id}", f"/runs/{run_id}/events"]
    return "\n".join(response_text(env.client.get(path)) for path in paths)


@pytest.mark.parametrize("kind", list(KINDS))
def test_m2_qa_ac7_no_canary_leaves_the_worker_through_the_real_pipeline(
    api_env: ApiEnv,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    kind: str,
) -> None:
    build, file_type, needs_ocr = KINDS[kind]
    data = build()

    # 1. The canaries are really there: the extraction itself reads them (otherwise every scan below is vacuous).
    path = docs.write(tmp_path, "canary.bin", data)
    pages, _ = extract_pages(path, file_type, Limits.from_dict(docs.real_limits()))
    read_back = " ".join(line.text for page in pages for line in page.lines)
    for token in READABLE:
        assert token in read_back, f"{token} was not read from the {kind}: the test would prove nothing"

    # 2. The worker gets a private temp dir (the supervisor passes TEMP/TMP through), so its files are the only ones.
    worker_tmp = tmp_path / "worker-temp"
    worker_tmp.mkdir()
    monkeypatch.setenv("TEMP", str(worker_tmp))
    monkeypatch.setenv("TMP", str(worker_tmp))
    watcher = DirWatcher(worker_tmp)
    watcher.start()

    queued = queue_typed(api_env, data, file_type)
    settings = real_settings(api_env)
    capfd.readouterr()  # discard output of the direct OCR read above
    with caplog.at_level(logging.DEBUG):
        assert process_real(api_env, settings) is True
    watcher.finish()

    run = run_row(api_env, queued.run_id)
    assert (run["status"], run["error_code"]) == ("completed", None)
    assert (run["extraction_summary"]["ocr"] is not None) == needs_ocr

    # 3. Nothing about the canaries in any table, log, output stream or API response.
    assert_no_canaries_in_db(api_env.engine, qa.CANARY_TOKENS)
    formatter = SafeJsonFormatter()
    captured = capfd.readouterr()
    assert_no_canaries(
        qa.CANARY_TOKENS,
        log_records=log_text(caplog.records),
        app_json_log_lines="\n".join(formatter.format(record) for record in caplog.records),
        stdout_and_stderr=captured.out + captured.err,
        api_responses=api_responses(api_env, queued.document_id, queued.run_id),
    )

    # 4. Storage: only the untouched original; no derived file (text, image or temp) next to it.
    stored = [path.relative_to(api_env.settings.storage_dir) for path in files_under(api_env.settings.storage_dir)]
    assert stored == [Path("originals") / queued.storage_key]
    assert_no_canaries(qa.CANARY_TOKENS, storage_listing=storage_listing(api_env.settings))

    # 5. The worker's temp dir: pytesseract's per-call files must have been used AND removed.
    if needs_ocr:
        assert watcher.names, "the watcher saw no temp file: the temp-dir redirection did not take effect"
    leftovers = sorted(path.name for path in worker_tmp.iterdir())
    print(
        f"AC7 {kind}: temp files seen during the run={sorted(watcher.names)}, "
        f"holding canary text while they existed={sorted(watcher.with_canary)}, left afterwards={leftovers}"
    )
    assert leftovers == [], f"the worker left files in its temp dir: {leftovers}"
