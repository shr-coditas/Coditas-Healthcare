# ADR-19 evidence — Windows Job Object probe

Spec: `specs/01-scope-and-architecture.md` ADR-19 · Requirement: `specs/00-requirements-analysis.md` Q21 · Acceptance
criteria this evidence supports: M1-AC8, M2-AC6.

## Question
How do we enforce a **hard** processing timeout (and memory cap) on PDF parsing / OCR on Windows, when PyMuPDF has no
timeout parameter, threads cannot interrupt native code, and OCR starts a child process (`tesseract.exe`)?

## Method
`docs/experiments/adr-19-probe/job_object_probe.py` — throw-away stand-in workers (a sleeper, a busy loop, a crasher,
memory allocators); **no PDFs, no PHI, no real OCR**. Supervisor = parent process using `multiprocessing` (`spawn`),
a pipe, `connection.wait([pipe, process.sentinel], timeout)`, and a Win32 Job Object created through `ctypes`
(no pywin32). Needs `psutil` only for liveness checks.

## Environment
Windows 11 Pro 10.0.26200, Python 3.13.14, run on 2026-12-02. Not run on POSIX (not available here).

## Results (verbatim output, one line per test)
```
[T1 terminate() only        ] classification=extraction_timeout elapsed=3.01s worker_alive=False CHILD_ALIVE=True
[T2 job + handshake         ] classification=extraction_timeout elapsed=3.01s worker_alive=False CHILD_ALIVE=False
[T2b job assigned LATE      ] classification=extraction_timeout elapsed=4.01s worker_alive=False CHILD_ALIVE=True
[T3 ActiveProcessLimit=1    ] classification=ok(exitcode=0) msgs=[('child', 'OSError', 'winerror=1816'), ('result', 'done')]
[T3b ActiveProcessLimit=4   ] classification=ok(exitcode=0) msgs=[('child', 'created', 'returncode_after_1s=None'), ('result', 'done')]
[T4 job memory 400MB, alloc 1.5GB] classification=ok(exitcode=0) msgs=[('alloc', 'MemoryError'), ('result', 'done')] exitcode=0
[T5 job memory covers CHILD too: worker 250MB + child 250MB, cap 400MB] ... msgs=[('child_rc', 1, 'child failed'), ('result', 'done', True)]
[T6 unexpected worker exit  ] classification=worker_crashed(exitcode=3) elapsed=0.13s exitcode=3
[T7 hung busy-loop worker   ] classification=extraction_timeout elapsed=2.02s (deadline 2s) worker_alive=False
```

## Findings → design consequences
| # | Finding | Consequence in the spec |
|---|---------|-------------------------|
| T1 | `Process.terminate()` kills the worker but **its child survives** (orphaned `tesseract.exe` stand-in keeps running). | A plain subprocess/multiprocessing timeout is not a hard guarantee for OCR. A Job Object is required on Windows. |
| T2 | A worker placed in a Job Object with `KILL_ON_JOB_CLOSE` dies together with its child when the supervisor closes the job handle. | Supervisor always ends a run by closing/killing the job (in a `finally`). |
| T2 vs T2b | A child started **before** the worker was assigned to the job **escapes** it. | The worker must be assigned **before** it does any work: it blocks on a "go" message from the supervisor, sent only after assignment. Timing must not be relied on. |
| T3 / T3b | `ActiveProcessLimit=1` made child creation fail inside the worker (`OSError`, winerror 1816); a limit of 4 allowed one child. | The limit is set to the smallest number that lets the worker plus the OCR child run (initial value 3, tuned in M2). A parser must not be able to fork-bomb. Fail = ordinary OSError the worker reports as a typed error. |
| T4 | A job memory limit made a 1.5 GB allocation raise `MemoryError` inside the worker, which the worker could catch and report. | Memory exhaustion is usually an *in-worker exception*, mapped to `worker_memory_exceeded`. |
| T5 | The **job-wide** limit also counted the child: worker 250 MB + child 250 MB under a 400 MB cap made the child fail. | Use the job-wide memory limit (not per-process) so the whole tree shares one cap. |
| T6 | An unexpected worker exit (here `os._exit(3)`) produces no result message; the supervisor sees the sentinel fire / the pipe break and the exit code. A normal exit also ends the pipe, so a pipe error alone is **not** proof of a crash. | Classify by "did a final result message arrive before the worker ended?" — no ⇒ `worker_crashed(exit_code)`. Catch `EOFError`/`OSError` on the pipe. |
| T7 | A hung busy-loop worker was killed at the deadline (2.02 s for a 2 s deadline) while the supervisor kept running. | Deadlines are enforced by the supervisor loop, never inside the worker. |

## Limits of this evidence (honest)
- Stand-ins only: real PyMuPDF/Tesseract hangs were not reproduced (neither is installed on this machine yet). M1-AC8
  and M2-AC6 repeat the checks with real parsers and OCR on pathological fixtures.
- Memory limit is **commit** memory; a native allocator failure inside a C library may crash the worker rather than
  raise `MemoryError`, which then surfaces as `worker_crashed` (T6 path). The spec accepts either classification
  and records the peak where it can.
- Not tested: nested-job behaviour when the API itself runs under another job (CI, IDE terminals); Windows 7.
- Not tested on Linux/macOS (see portability section of ADR-19).
- One run of each test; timings are indicative, not benchmarks.

## Reproduce
```
pip install psutil
python docs/experiments/adr-19-probe/job_object_probe.py
```
