"""The streaming receiver: counts and hashes while reading, stops at the limit, keeps nothing on failure."""

import asyncio
import hashlib
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from app.pipeline.intake import IntakeRejected
from app.pipeline.upload_stream import FRAMING_ALLOWANCE_BYTES, ReceivedUpload, receive_upload

BOUNDARY = "TESTBOUNDARY"
CONTENT_TYPE = f"multipart/form-data; boundary={BOUNDARY}"
CHUNK = 1000


def part_header(name: str, filename: str | None = None) -> bytes:
    """The multipart part header for a form field (a file part when `filename` is given)."""
    disposition = f'form-data; name="{name}"' + (f'; filename="{filename}"' if filename else "")
    return f"--{BOUNDARY}\r\nContent-Disposition: {disposition}\r\n\r\n".encode()


def multipart_body(*parts: tuple[str, bytes]) -> bytes:
    """A complete body: each part is (field name, content); parts named `file` carry a client file name."""
    body = b""
    for name, content in parts:
        body += part_header(name, "client-name.pdf" if name == "file" else None) + content + b"\r\n"
    return body + f"--{BOUNDARY}--\r\n".encode()


class CountingStream:
    """An async byte stream that records how many chunks the receiver pulled from it."""

    def __init__(self, chunks: list[bytes], endless_filler: bool = False) -> None:
        self.chunks = chunks
        self.endless_filler = endless_filler
        self.pulled = 0

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self.chunks:
            self.pulled += 1
            yield chunk
        while self.endless_filler:
            self.pulled += 1
            yield b"\x00" * CHUNK


def chunked(data: bytes, size: int = CHUNK) -> list[bytes]:
    """Split a body into stream chunks."""
    return [data[i : i + size] for i in range(0, len(data), size)]


def receive(stream: CountingStream, tmp_path: Path, max_bytes: int, content_type: str = CONTENT_TYPE) -> ReceivedUpload:
    """Run the receiver on a stream."""
    return asyncio.run(receive_upload(stream, content_type, tmp_path / "tmp", max_bytes))


def tmp_files(tmp_path: Path) -> list[Path]:
    """Files left in the temp folder."""
    return [p for p in (tmp_path / "tmp").glob("*") if p.is_file()]


def test_m1_ac3_stream_receives_counts_hashes_and_keeps_only_the_head(tmp_path: Path) -> None:
    content = b"%PDF-1.7\n" + bytes(range(256)) * 10
    received = receive(CountingStream(chunked(multipart_body(("file", content)))), tmp_path, 100_000)
    assert received.size_bytes == len(content)
    assert received.sha256 == hashlib.sha256(content).hexdigest()
    assert received.head == content[:16]
    assert received.path.read_bytes() == content
    assert received.path.parent == tmp_path / "tmp"
    assert "client-name" not in received.path.name


def test_m1_ac3_stream_exactly_the_limit_is_accepted_and_one_more_byte_is_not(tmp_path: Path) -> None:
    limit = 5000
    ok = receive(CountingStream(chunked(multipart_body(("file", b"a" * limit)))), tmp_path, limit)
    assert ok.size_bytes == limit
    ok.path.unlink()
    with pytest.raises(IntakeRejected) as caught:
        receive(CountingStream(chunked(multipart_body(("file", b"a" * (limit + 1))))), tmp_path, limit)
    assert (caught.value.code, caught.value.http_status) == ("file_too_large", 413)
    assert tmp_files(tmp_path) == []


def test_m1_ac3_stream_reading_stops_at_the_limit_instead_of_consuming_an_endless_upload(tmp_path: Path) -> None:
    limit = 10 * CHUNK
    stream = CountingStream(chunked(part_header("file", "x.pdf")), endless_filler=True)
    with pytest.raises(IntakeRejected) as caught:
        receive(stream, tmp_path, limit)
    assert caught.value.code == "file_too_large"
    assert stream.pulled <= 15, "must stop right after the limit, not read the rest of the stream"
    assert tmp_files(tmp_path) == []


def test_m1_ac3_stream_a_huge_non_file_field_is_also_cut_off(tmp_path: Path) -> None:
    limit = 2 * CHUNK
    stream = CountingStream(chunked(part_header("notes")), endless_filler=True)
    with pytest.raises(IntakeRejected) as caught:
        receive(stream, tmp_path, limit)
    assert caught.value.code == "file_too_large"
    assert stream.pulled <= (limit + FRAMING_ALLOWANCE_BYTES) // CHUNK + 5
    assert tmp_files(tmp_path) == []


@pytest.mark.parametrize(
    ("body", "content_type"),
    [
        pytest.param(multipart_body(("note", b"hello")), CONTENT_TYPE, id="no-file-field"),
        pytest.param(multipart_body(("file", b"")), CONTENT_TYPE, id="empty-file-part"),
        pytest.param(b"not multipart at all", "application/pdf", id="not-multipart"),
        pytest.param(b"not multipart at all", None, id="no-content-type"),
        pytest.param(b"garbage without any boundary lines", CONTENT_TYPE, id="malformed-body"),
        pytest.param(b"", CONTENT_TYPE, id="empty-body"),
    ],
)
def test_m1_ac3_stream_no_usable_file_is_an_empty_upload_and_leaves_no_temp_file(
    tmp_path: Path, body: bytes, content_type: str | None
) -> None:
    with pytest.raises(IntakeRejected) as caught:
        asyncio.run(receive_upload(CountingStream(chunked(body)), content_type, tmp_path / "tmp", 10_000))
    assert (caught.value.code, caught.value.http_status) == ("empty_file", 422)
    assert tmp_files(tmp_path) == []


def test_m1_ac3_stream_only_the_first_file_part_is_kept(tmp_path: Path) -> None:
    body = multipart_body(("file", b"first part"), ("file", b"second part, ignored"))
    received = receive(CountingStream(chunked(body)), tmp_path, 10_000)
    assert received.path.read_bytes() == b"first part"
