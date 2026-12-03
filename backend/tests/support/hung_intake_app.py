"""The real app with its intake open-test swapped for one that hangs (test-only; run by uvicorn in the AC9 test).

The swap happens in the API process only; the spawned worker imports just the stand-in target, so no parser loads.
"""

from app.pipeline import intake

intake.WORKER_TARGET = "tests.support.worker_targets:hang_intake"

from app.main import app as app  # noqa: E402  (must come after the swap)
