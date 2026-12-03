"""Receive an upload as a stream: count, hash and spool the `file` part to a temp file, stop reading at the size limit.

Starlette's own `UploadFile` parsing would spool the whole body before the route runs, so the limit could not stop
the read. Here the request body is fed chunk by chunk into python-multipart's parser instead (06 "M1 intake rules").
The client's filename and Content-Type are never read: only the part's field name decides what is kept.
"""

import hashlib
import os
import tempfile
from collections.abc import AsyncIterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from python_multipart.exceptions import FormParserError
from python_multipart.multipart import MultipartParser, parse_options_header
from starlette.concurrency import run_in_threadpool

from app.pipeline.intake import IntakeRejected

FILE_FIELD = b"file"
HEAD_BYTES = 16
# Multipart framing (boundaries, headers, other form fields) allowed on top of the file limit before the read stops.
# Also the largest single part header accepted, so a very long client filename is simply ignored, not an error.
FRAMING_ALLOWANCE_BYTES = 64 * 1024


@dataclass(frozen=True)
class ReceivedUpload:
    """A spooled upload: where it is, how big, its SHA-256 and its first bytes (for the type sniff)."""

    path: Path
    size_bytes: int
    sha256: str
    head: bytes


class FileFieldCollector:
    """Parser callbacks: keep the first part named `file`, count and hash its bytes, refuse more than `max_bytes`."""

    def __init__(self, sink: BinaryIO, max_bytes: int) -> None:
        self.sink = sink
        self.max_bytes = max_bytes
        self.hasher = hashlib.sha256()
        self.size = 0
        self.head = b""
        self.found_file = False
        self.collecting = False
        self.headers: dict[bytes, bytes] = {}
        self.field = b""
        self.value = b""

    def callbacks(self) -> Any:
        """The callback table python-multipart expects."""
        return {
            "on_part_begin": self.on_part_begin,
            "on_header_field": self.on_header_field,
            "on_header_value": self.on_header_value,
            "on_header_end": self.on_header_end,
            "on_headers_finished": self.on_headers_finished,
            "on_part_data": self.on_part_data,
            "on_part_end": self.on_part_end,
        }

    def on_part_begin(self) -> None:
        self.headers = {}
        self.collecting = False

    def on_header_field(self, data: bytes, start: int, end: int) -> None:
        self.field += data[start:end]

    def on_header_value(self, data: bytes, start: int, end: int) -> None:
        self.value += data[start:end]

    def on_header_end(self) -> None:
        self.headers[self.field.lower()] = self.value
        self.field = b""
        self.value = b""

    def on_headers_finished(self) -> None:
        """Start keeping bytes if this is the first part and its field name is `file` (the filename is ignored)."""
        _, options = parse_options_header(self.headers.get(b"content-disposition", b""))
        self.collecting = not self.found_file and options.get(b"name") == FILE_FIELD
        self.found_file = self.found_file or self.collecting

    def on_part_data(self, data: bytes, start: int, end: int) -> None:
        if self.collecting:
            self.keep(data[start:end])

    def on_part_end(self) -> None:
        self.collecting = False

    def keep(self, chunk: bytes) -> None:
        """Write one chunk of the file; raise before writing if it would pass the limit."""
        if self.size + len(chunk) > self.max_bytes:
            raise IntakeRejected("file_too_large", "upload_limit")
        self.size += len(chunk)
        self.hasher.update(chunk)
        self.sink.write(chunk)
        if len(self.head) < HEAD_BYTES:
            self.head = (self.head + chunk)[:HEAD_BYTES]


def multipart_boundary(content_type: str | None) -> bytes:
    """The multipart boundary from the Content-Type header; anything else has no file part to read."""
    media_type, options = parse_options_header((content_type or "").encode("latin-1", errors="replace"))
    boundary = options.get(b"boundary")
    if media_type != b"multipart/form-data" or not boundary:
        raise IntakeRejected("empty_file", "not_multipart")
    return bytes(boundary)


async def feed_parser(chunks: AsyncIterable[bytes], parser: MultipartParser, body_limit: int) -> None:
    """Push the request body into the parser chunk by chunk; stop reading once `body_limit` bytes were seen."""
    received = 0
    async for chunk in chunks:
        received += len(chunk)
        if received > body_limit:
            raise IntakeRejected("file_too_large", "body_limit")
        await run_in_threadpool(parser.write, chunk)
    await run_in_threadpool(parser.finalize)


async def spool_file_part(
    chunks: AsyncIterable[bytes], boundary: bytes, sink: BinaryIO, max_bytes: int
) -> FileFieldCollector:
    """Parse the body into `sink`; malformed multipart counts as an upload with no file."""
    collector = FileFieldCollector(sink, max_bytes)
    parser = MultipartParser(boundary, collector.callbacks(), max_header_size=FRAMING_ALLOWANCE_BYTES)
    try:
        await feed_parser(chunks, parser, max_bytes + FRAMING_ALLOWANCE_BYTES)
    except FormParserError as exc:
        raise IntakeRejected("empty_file", "bad_multipart") from exc
    return collector


def require_content(collector: FileFieldCollector) -> None:
    """No file part, or a file part with no bytes, is an empty upload."""
    if not collector.found_file or collector.size == 0:
        raise IntakeRejected("empty_file", "zero_bytes")


async def receive_upload(
    chunks: AsyncIterable[bytes], content_type: str | None, tmp_dir: Path, max_bytes: int
) -> ReceivedUpload:
    """Spool the upload to a random-named temp file. On any failure the temp file is removed before re-raising."""
    boundary = multipart_boundary(content_type)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=tmp_dir, prefix="upload-", suffix=".part")
    path = Path(name)
    try:
        with os.fdopen(handle, "wb") as sink:
            collector = await spool_file_part(chunks, boundary, sink, max_bytes)
        require_content(collector)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return ReceivedUpload(path, collector.size, collector.hasher.hexdigest(), collector.head)
