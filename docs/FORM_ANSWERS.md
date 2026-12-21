# DoraHacks submission — paste-ready answers

Hackathon: **Tether VisionPsy Hackathon: Build Agents That See** (https://dorahacks.io/hackathon/visionpsy/detail)
Track: **01 · Everyday apps** (single track)
Submission window: 2027-01-11 21:00 KST → 2027-01-18 01:00 KST
Registration: done 2026-12-21 (DoraHacks @gyubinh001, Looking for teammates = No)

---

## Project name

```
SeeNote — everyday documents → what · by when · how much
```

## Tagline (one line)

```
Point it at a pill envelope, a receipt or a utility bill. VisionPsy2-850M reads it locally and tells you what it is, when you must act and how much — with the exact line it read.
```

## Description (who it helps · what we built this week · what we reused)

```
SeeNote helps Korean households — a busy worker, a student, or an adult child helping their parents — deal with the small paper trail of daily life: pharmacy envelopes (약봉투), receipts (영수증) and utility bills (공과금 고지서). Each carries a what, a deadline and an amount in small print, and the one people miss is the deadline.

Give SeeNote a photo. VisionPsy2-850M (qvac/VisionPsy2-850M-GGUF, q4_k_m-imat + mmproj Q8, upstream llama.cpp b13565, CPU only) first says what kind of document it is, then reads a small type-specific JSON object: the amount and its Korean quote, the deadline and its quote, items, directions. Plain Python rules check the answer against its own quotes, the line-item sum and the calendar; if the photo looks soft (OpenCV Laplacian variance < 600) or a check raises doubt, the agent crops and enlarges the key region, asks VisionPsy2 to look again, and compares the two readings field by field. The note shows What / By when / How much with the exact quote, the zoom crops and every raw answer behind it; the user can press "Looks right ✓", fix a field (labelled manual correction), or export the deadline as an .ics calendar file.

Everything runs locally on a 4 vCPU CPU box (25–36 s per document); no cloud API, no key, no OCR engine — VisionPsy2 is the only vision model.

Built this week: the agent pipeline (photo check → triage → read → validate → zoom re-read → compose), the web app and CLI, three fictional sample documents including a deliberately blurry gas bill, 30 tests, and RESULTS.md with three recorded runs.

Reused: QVAC's official llama.cpp recipe (tether-ai-research/qvac-visionpsy2: same GGUF, token budgets, non-thinking mode), upstream llama.cpp b13565 prebuilt binaries, Flask, OpenCV, Pillow.
```

---

## Required form question 1
**"What did VisionPsy2 do in your project? Include the model version, your device and the role of any other tools."**

```
VisionPsy2-850M did every visual read in SeeNote — it is the only model in the project.

Model version: qvac/VisionPsy2-850M-GGUF — VisionPsy2-850M-q4_k_m-imat.gguf (464 MB) + mmproj-VisionPsy2-850M-q8.gguf (114 MB) — run through upstream llama.cpp b13565 llama-server (OpenAI-compatible /v1/chat/completions), --jinja --reasoning off (non-thinking), temperature 0, context 3072, --image-min-tokens 512 --image-max-tokens 1024, CPU only.

Device: Debian 13 container, 4 vCPU (AMD EPYC), 4 GB RAM, no GPU. One VisionPsy2 call takes ~10–14 s; a whole document 25–36 s.

What it did, per document (all prompts in seenote/prompts.py and verbatim in results/raw/*.txt):
1) Triage — one line: pharmacy_envelope | receipt | utility_bill | other (~9–10 s).
2) Read fields — one small type-specific JSON, e.g. for the gas bill: issuer, billing month, usage, amount_krw + Korean quote + label, due_date + Korean quote, "unclear" (~11–14 s).
3) Zoomed re-read — OpenCV crops and enlarges a key region (header / medication block / amount box / bottom line); VisionPsy2 reads the crop and says what it sees; the app compares the two readings per field and marks "verified" or "two readings — check". On the receipt the zoom read returned the real 교환·환불 line that the full-photo read had hallucinated ("이전 거래에서 환불이 불가능").

Other tools (no model, no OCR):
- OpenCV: Laplacian sharpness metric, brightness, crop + unsharp enlarge. It never reads text.
- Python rules (seenote/agent.py, normalize.py): evidence matching (does the amount/date appear in the model's own quote?), Korean date/amount normalisation, item-sum check, past-date sanity, D-day, return-deadline arithmetic (purchase date + N days).
- Pillow (sample document rendering), Flask + vanilla JS (UI: trace, crops, labelled corrections, .ics export). Nothing else reads text from the image.
```

## Required form question 2
**"Where are your test results? Link them here or give a repo path like RESULTS.md. Add your public demo (up to 2 minutes) under + Video on the Build form."**

```
RESULTS.md → https://github.com/gyubinh001/seenote/blob/main/RESULTS.md
Machine-readable output of the canonical run: results/01_pharmacy_envelope.json, results/02_receipt.json, results/03_gas_bill_blurry.json
After the labelled manual corrections: results/final/*.json ,  summary: results/summary.json ,  verbatim prompts + VisionPsy2 answers: results/raw/*.txt ,  zoom crops: results/crops/*.jpg

Three Everyday-apps inputs:
1) 약봉투 · pharmacy envelope (sharp): What = 아세트아미노펜정 500mg · 아목시실린캡슐 250mg (1일 3회 식후 30분) · By when = 2026-12-20 (take until, verified) · How much = ₩8,400. Zoom re-read fixed the shop name 한살약국 → 햇살약국 and one medicine name; one vowel was a labelled manual correction (캡솔 → 캡슐).
2) 영수증 · receipt (sharp): What = 푸른문구사, 3 items · By when = 2027-01-02 (return deadline; SeeNote derived it: purchase 2026-12-19 + 14 days from the printed rule) · How much = ₩20,000. The full photo hallucinated the return policy ("이전 거래에서 환불이 불가능"); the rule check flagged it and a zoomed bottom crop read the real line "교환·환불은 구입일로부터 14일 이내". Item 불펜 → 볼펜 was a labelled manual correction.
3) 공과금 고지서 · gas bill (blurry — the tricky case): defocus + shake + glare + fold shadow; Laplacian variance 158 vs threshold 600. The soft-photo check forced a zoomed re-read of the amount box; both reads agreed: By when = 2026-12-31 (payment due, verified) · How much = ₩42,380 (verified) · What = 도시가스 요금 납부 고지서 2026년 11월분, 사용량 32 m³.

One mistake and how the app handled it: the hallucinated receipt return policy above (rule check → zoomed re-read → "two readings — check" → user confirms "Looks right ✓"). Limitations and what might still go wrong are in RESULTS.md.

Demo video (1:51, English, public): https://youtu.be/zHELvVvH3Xw
Reproduce: bash scripts/setup.sh && python scripts/reproduce_results.py --serve --today 2026-12-21
Tests: pytest -q (30 passed, scripted model — no weights needed; GitHub Actions: https://github.com/gyubinh001/seenote/actions)
```

## Required form question 3
**"What's one thing you'd like Research to improve? Describe a tricky example, what you expected and what VisionPsy2 returned."**

```
Korean glyph discrimination in small print — and binding a date to its label.

Tricky example 1: the receipt's item line "볼펜 세트 0.5mm". Expected: "볼펜 세트 0.5mm". VisionPsy2 returned "불펜 세트 0.5mm 3,500원" on the full photo and again on a 1.76× sharpened crop of the item table. Same pattern on the pharmacy envelope: "아목시실린캡슐" came back as "아목시실린캡솔" (full photo and body crop) and "햇살약국" as "한살약국" on the full photo — only a 1.45× header crop read "햇살약국". Expected 볼펜 / 캡슐 / 햇살; returned 불펜 / 캡솔 / 한살.

Tricky example 2: the gas bill has two dates — 사용기간 2026.11.01 ~ 2026.11.30 and 납부기한 2026년 12월 31일. Expected due date 2026-12-31; a one-shot unguided prompt returned due_date "2026-11-30" (the end of the usage period) with due_date_evidence "2026년 12월 31일" — the right line quoted next to the wrong date.

What I'd like Research to improve: (1) fine-grained Hangul discrimination (ㅗ/ㅜ, ㅐ/ㅔ, 받침 ㄹ/ㄴ) for small document print at ~512–1024 visual tokens, and (2) binding a date value to the printed label it belongs to when a document contains several dates.
```

## Optional form fields

- **Community Reach (optional)** — leave blank (no public third-party link yet).
- **Local gathering (optional)** — leave blank (joined entirely online).

## Build form fields checklist (fill on 2027-01-11 21:00 KST ~ 2027-01-18 01:00 KST)

| Field | Value |
|---|---|
| Track | 01 · Everyday apps |
| Project name | SeeNote — everyday documents → what · by when · how much |
| GitHub repo | https://github.com/gyubinh001/seenote (public, MIT) |
| Video | https://youtu.be/zHELvVvH3Xw (1:51, public) |
| Results | https://github.com/gyubinh001/seenote/blob/main/RESULTS.md |
| Description | block above |
| Q1 / Q2 / Q3 | blocks above |
| Q4 Community Reach / Q5 Local gathering | blank |
