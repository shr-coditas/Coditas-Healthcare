# M2b manual test: dashboard shell and document detail

Synthetic data only. Run PowerShell commands from the repo root. Ports: Postgres **5434**, backend **8001**, dashboard **5173**.
M2b changes only the dashboard (no backend change). Spec: `specs/06-milestones.md` section "M2b", decision D17 in `specs/09`.

## 0. Start everything

```powershell
docker compose up -d
cd backend; .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```
In a second terminal restart the dashboard (a new package, `react-router`, was installed, so an already-running dev server must be restarted):
```powershell
cd frontend; npm run dev
```
Open http://127.0.0.1:5173. Expect: the new layout with a left sidebar and a green "System operational" pill top right.

## 1. Shell and sidebar (M2b-AC1)

- Expect the project name and logo at the top of the sidebar, links **Overview** and **Documents**, then a "Coming later" divider with six greyed items: Redaction (M3), Extraction (M4), Agent trace (M5), Evaluation (M6), Review (M7), History and audit (M7).
- Press **Tab** repeatedly: focus visits only Overview, Documents and the page's own controls, never the greyed items. Click a greyed item: nothing happens.
- The yellow notice "Learning project · synthetic documents only · not HIPAA compliant" stays visible at the bottom of the sidebar on every page.
- The active link is highlighted (Overview on `/`, Documents on `/documents` and on a document page).

## 2. Overview and upload (M2b-AC4)

- Expect four count cards (Total, In progress, Completed, Failed) and "Recent documents" with a "View all" link.
- Upload `backend\tests\data\synthetic\m0-tabular-p1.pdf` (drag it on or "Choose file"). Expect "Uploaded as doc-xxxxxx", the counts update, the document appears at the top of Recent documents and moves queued → running → completed by itself (no reload).
- Upload an empty file or a renamed `.txt`: the rejection reason shows on the upload form only; the list does not change.

## 3. Documents list (M2b-AC5)

Open **Documents**. Expect the table (label, type, pages, size, status, uploaded). The label is a link; no filename and no link to the original anywhere. Click a label.

## 4. Document detail (M2b-AC6), compare with your mock-up

For a completed scanned document (for example the JPEG you used for M2) expect, top to bottom:
- Breadcrumb "Documents > doc-xxxxxx", header with the label, a green **Completed** pill, "JPEG · 1 page · 31.5 KiB" and the upload time.
- Three cards: **OCR Confidence** ring (mean over OCR pages; "High / Medium / Low confidence in text recognition"), **Processing Time**, **Pages Processed**.
- Document Preview (Original selected; **Processed** disabled "Coming in M3"), Processing Information, an amber **Warnings** card with a count chip (only if the run has warnings), Processing Timeline (stage rows plus "Processing finished"), Pages table with warning chips (scrolls sideways inside its card on a narrow window).
- For a text-layer PDF: the ring shows "-" with "OCR not used", OCR engine "Not used", and no Warnings card.
- Right after an upload, open the new document quickly: the timeline shows "Queued" or "In progress" and fills in on its own every 2 seconds, then stops (the browser's Network tab shows no more repeating calls once it is completed).

## 5. Preview of the original and the audit trail (M2b-AC7)

Before opening any document, note the count (it only changes when you click):
```powershell
docker exec healthcare-postgres psql -U healthcare -d healthcare-dev -t -c "select count(*) from audit_log where action='original_accessed'"
```
1. Open a document detail page. Expect the preview area to say "The original is not loaded until you ask for it" with a **Show original** button; the count is unchanged (reloading the page does not change it either).
2. Click **Show original**. Expect the page image (PNG/JPEG) or the PDF viewer, and the count **up by exactly 1**.
3. Click it for a PDF document and for an image document. Expect an embedded PDF viewer for the PDF and a picture for the image.
4. Leave the page and come back: the preview is idle again (nothing is kept).
5. The Network tab shows the one request `GET /api/documents/<id>/original`; the response headers still include `Cache-Control: no-store`.

## 6. Unknown addresses (M2b-AC3)

- http://127.0.0.1:5173/nowhere: "Page not found" with a link back to Documents.
- http://127.0.0.1:5173/documents/not-a-real-id: "Document not found" with a link back.
- On a document page press the browser **Back** and **Forward** buttons and **reload**: you land on the same pages.

## 7. Negative checks: the status pill (M2b-AC2)

```powershell
docker stop healthcare-postgres
```
Reload: the pill turns red, "Database unavailable" (the page may also show "Could not load documents" with a Retry button). Then:
```powershell
docker start healthcare-postgres
```
Stop the backend (Ctrl+C in its terminal) and reload: red "Backend unreachable". Start it again and reload: green "System operational".

## 8. A failed run (optional, from the M2 test)

Follow `docs/manual-tests/m2.md` section 4 (wrong `TESSERACT_CMD`), upload `scan.pdf`, open its detail page. Expect a red **Failure** card with `ocr_unavailable` and its explanation, a red "Processing failed" timeline row, "-" in the confidence and pages cards, and no Pages table. Remember to restore the backend afterwards.

## 9. Keyboard pass

With the keyboard only: Tab to a document link and press Enter, Tab to "Show original" and press Enter. Focus is always visible (purple outline). Nothing steals focus while a run is updating.

## 10. Cleanup

The preview clicks left `original_accessed` rows in `audit_log` (expected). To clear dev data: see `docs/manual-tests/m2.md` section 6.

## Known limits

- Light theme only; designed for windows 1024 px wide or more (below 900 px the sidebar stacks above the content).
- The OCR ring caption thresholds (High 85 and above, Medium 70 to 85, Low below 70) are my choice, listed in D17 for your review.
- No real-device or cross-browser check was done: only Chrome, at one window size, by me, against the running dev servers.
