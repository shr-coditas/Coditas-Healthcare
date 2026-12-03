"""The extraction worker's answer, as the supervisor accepts it (specs/06 "M2 detailed design", specs/03).

Metadata only: there is deliberately no field that could carry text, and every model forbids unknown fields, so a
worker (or a compromised document) cannot smuggle text through the pipe into the database. Anything that does not
validate is a `worker_protocol_error` - the supervisor never tries to repair an answer.
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

PageWarning = Literal["blank_page", "low_resolution", "rotation_corrected", "rotation_uncertain", "ocr_fallback"]
DocumentWarning = Literal[
    "blank_page", "low_resolution", "rotation_corrected", "rotation_uncertain", "ocr_fallback", "no_text_found"
]
WorkerFailureCode = Literal["ocr_unavailable", "extraction_failed"]

# Closed set of run error codes the extraction stage can produce (06 M2 detailed design).
EXTRACTION_ERROR_CODES = frozenset(
    {
        "extraction_timeout",
        "worker_crashed",
        "worker_memory_exceeded",
        "worker_isolation_unavailable",
        "worker_protocol_error",
        "ocr_unavailable",
        "extraction_failed",
    }
)
WORKER_PROTOCOL_ERROR = "worker_protocol_error"
VERSION_PATTERN = r"^[A-Za-z0-9._+-]{1,40}$"  # a version string such as "5.3.3.20231005"; cannot hold a sentence


class StrictModel(BaseModel):
    """Base for everything crossing the pipe: no unknown fields, no type coercion."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class PageSummary(StrictModel):
    """What the worker measured on one page. No text."""

    page_no: Annotated[int, Field(ge=1)]
    text_source: Literal["pdf_text", "ocr"]
    ocr_confidence: Annotated[float, Field(ge=0, le=100)] | None
    line_count: Annotated[int, Field(ge=0)]
    word_count: Annotated[int, Field(ge=0)]
    rotation_corrected: Literal[0, 90, 180, 270]
    warnings: list[PageWarning]
    duration_ms: Annotated[int, Field(ge=0)]


class OcrInfo(StrictModel):
    """Which OCR engine produced any OCR page (ADR-22: Tesseract only)."""

    engine: Literal["tesseract"]
    version: Annotated[str, Field(pattern=VERSION_PATTERN)]


class ExtractionSummary(StrictModel):
    """The stored form (`processing_runs.extraction_summary`) and the API form: success answer minus `ok`."""

    page_count: Annotated[int, Field(ge=1)]
    pages: list[PageSummary]
    warnings: list[DocumentWarning]
    ocr: OcrInfo | None

    @model_validator(mode="after")
    def pages_match_page_count(self) -> "ExtractionSummary":
        """One entry per page, numbered 1..page_count in order."""
        if [page.page_no for page in self.pages] != list(range(1, self.page_count + 1)):
            raise ValueError("pages must be numbered 1..page_count")
        return self


class ExtractionSuccess(ExtractionSummary):
    """`{"ok": true, ...}`."""

    ok: Literal[True]


class ExtractionFailure(StrictModel):
    """`{"ok": false, "code": ...}`: the worker ran but could not finish; the code is from a closed set."""

    ok: Literal[False]
    code: WorkerFailureCode


def parse_worker_answer(value: Any) -> ExtractionSuccess | ExtractionFailure | None:
    """The validated answer, or None if it is anything else (which the caller reports as `worker_protocol_error`)."""
    if not isinstance(value, dict):
        return None
    model: type[ExtractionSuccess] | type[ExtractionFailure]
    if value.get("ok") is True:
        model = ExtractionSuccess
    elif value.get("ok") is False:
        model = ExtractionFailure
    else:
        return None
    try:
        return model.model_validate(value)
    except ValidationError:
        return None


def summary_of(success: ExtractionSuccess) -> dict[str, Any]:
    """The JSON stored in `processing_runs.extraction_summary`: the answer without the `ok` flag."""
    return success.model_dump(mode="json", exclude={"ok"})
