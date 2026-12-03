# The journey of an uploaded file, and when the worker is used

Plain-English overview. The exact rules are in `specs/01-scope-and-architecture.md` (§2.1, ADR-19, ADR-25) and
`specs/06-milestones.md` (M1 intake rules). If this page and the specs disagree, the specs win.

## 1. The journey of one uploaded file

```
 USER                 WEB SERVER (FastAPI)                    WORKER (locked room)
  |                          |                                        |
  |-- upload PDF ----------->|                                        |
  |                          |-- quick check: first bytes say PDF? -->|(no worker yet)
  |                          |                                        |
  |                          |== STAGE A: intake check ==============>| opens file, counts pages,
  |                          |   (worker starts, 10 s limit)          | looks for JavaScript/damage,
  |                          |<============ "ok" or reject code ======| renders each page small
  |<-- "rejected: encrypted"-|        (worker is destroyed)           |
  |      or "202 accepted" --|                                        |
  |                          |  saves original + run status "queued"  |
  |                          |                                        |
  |            ........ later, in the background ........             |
  |                          |                                        |
  |                          |== STAGE B: full processing ===========>| reads the text, runs OCR
  |                          |   (new worker, 60 s limit)             | on scans, finds and
  |                          |                                        | REMOVES patient details
  |                          |<====== only the cleaned-up text =======| (names, dates, IDs)
  |                          |        (worker is destroyed)           |
  |                          |                                        |
  |                          |-- checks the cleaned text is safe      |
  |                          |-- sends cleaned text to the AI -----> (outside, Groq)
  |                          |-- checks the AI's answer, saves it     |
  |<-- shows result on dashboard                                      |
```

The worker is used twice for every file, and each time it is a new worker that is thrown away afterwards.

## 2. Which milestone switches on which stage

```
 M1  upload + intake check      Stage A  ████████  worker used here
                                Stage B  (not yet) the file just waits as "queued"

 M2  text extraction            Stage A  ████████
                                Stage B  ████████  worker reads text and runs OCR,
                                                   but sends back only counts and timings,
                                                   never the text itself

 M3  PHI redaction              Stage A  ████████
                                Stage B  ████████  worker now also removes patient details
                                                   and returns the cleaned text

 M4  AI extraction              Stage A + B as above. The AI step runs in the web server,
                                NOT in the worker, and only after the cleaned text passes checks.
```

## 3. Why it is built this way

```
 Original file with patient details      Cleaned text (details removed)
 ┌─────────────────────────┐             ┌─────────────────────────┐
 │  EXISTS ONLY INSIDE THE │ ──────────► │ web server, database,   │
 │  WORKER, in memory      │  worker     │ AI provider may see it  │
 │  Dies when worker dies  │  cleans it  │                         │
 └─────────────────────────┘             └─────────────────────────┘
```

## 4. When things go wrong

The worker is killed and the file is stopped. Nothing ever reaches the AI.

| What happens | Result |
|---|---|
| Takes too long | killed, `extraction_timeout` |
| Uses too much memory | `worker_memory_exceeded` |
| Crashes | `worker_crashed` |
| Can't be locked in the room | `worker_isolation_unavailable` |
| Sends back something strange | `worker_protocol_error` |

In Stage A these show up to the user as a "server problem" message (`503 intake_unavailable`). In Stage B the run is
marked failed. Only one worker runs at a time; a second upload waits its turn.
