# SeeNote

**Point it at a pill envelope, a receipt or a utility bill. VisionPsy2 reads the photo on your own machine, and SeeNote tells you what it is, when you must act, and how much — with the exact line it read, so you can check it against the photo.**

Built for the **Tether VisionPsy Hackathon: Build Agents That See** (DoraHacks) — track **01 · Everyday apps**.

**▶ Demo video (1:51, English, public): https://youtu.be/zHELvVvH3Xw** · Results: [`RESULTS.md`](RESULTS.md) · DoraHacks answers: [`docs/FORM_ANSWERS.md`](docs/FORM_ANSWERS.md)

<p align="center">
  <img src="docs/screens/01-01_pharmacy_envelope-full.png" alt="SeeNote reading a pharmacy envelope" width="900"/>
</p>

---

## What problem, and who it helps

Korean households collect small documents that each carry three things: a **what**, a **deadline**, and an **amount**. A pharmacy envelope (약봉투) says when to take the medicine and how much it cost. A utility bill (공과금 고지서) says how much to pay and by when. A receipt (영수증) says what was bought, for how much, and whether it can be returned. The print is small, the photo is often blurry, and the one thing people miss is the deadline.

SeeNote is for a busy worker, a student, or an adult child helping their parents: drop a photo, get the three answers, and see the line VisionPsy2 read so you can trust or fix it. **Everything runs locally on CPU** — a photo of a bill, medicine or receipt never leaves the computer. No cloud API, no account, no key.

## What SeeNote does

1. **Photo check** (OpenCV, no OCR): measures sharpness with the Laplacian variance and flags a soft / dark / small photo.
2. **What is this?** — VisionPsy2-850M triage: `pharmacy_envelope | receipt | utility_bill | other`.
3. **Read the fields** — VisionPsy2-850M reads a small, type-specific JSON object (amount + Korean quote, deadline + Korean quote, items, directions…).
4. **Check the answer with rules** (plain Python): does the amount appear in its quote, does the date match its quote, do line items add up to the total, is the deadline already in the past, did the photo look soft?
5. **Zoomed re-read** — VisionPsy2 looks again at an enlarged, lightly sharpened crop of the key region (header / medication block / amount box / bottom line of the receipt) and the two readings are compared field by field.
6. **Compose the note** — three cards: **What / By when / How much**, each with a confidence chip, the exact Korean quote, and the readings behind it. The user can press **Fix** (a manual correction is labelled with what VisionPsy2 originally said) or **Looks right ✓**, and export the deadline as a calendar file (`.ics`).

The same pipeline is available as a **web app** (`python -m seenote.web`) and a **CLI** (`python -m seenote analyze …`).

### How the pieces divide the work

| Part | What it does | Is it a model? |
|---|---|---|
| **VisionPsy2-850M** (qvac/VisionPsy2-850M-GGUF, `q4_k_m-imat` + `mmproj` Q8, via upstream llama.cpp `b13565`, CPU) | **Every visual read**: document type, Korean text, amounts, dates, items, directions, zoomed re-reads | Yes — the only model |
| OpenCV | Sharpness/brightness metrics, cropping and enlarging the zoom crop | No OCR — it never reads text |
| Python rules (`seenote/agent.py`) | Evidence matching, amount/date normalisation, item-sum check, D-day, return-deadline arithmetic | No |
| Flask UI + vanilla JS | Show the photo, the crops, the raw model answers, allow labelled corrections | No |

No second model, no OCR engine, no cloud call. That is deliberate: the score criterion "what VisionPsy2 contributes" is easy to check here — pull VisionPsy2 out and nothing on the screen can be read.

### Prompts

All prompts are short and verbatim in [`seenote/prompts.py`](seenote/prompts.py) (the full text is also repeated in every `results/raw/*.txt`). The image always comes **before** the question and the server runs in non-thinking mode (`--jinja --reasoning off`, the official `enable_thinking=false`). Examples:

- Triage — *"Look at this photo of a Korean household document. Answer on ONE line in exactly this format: `<type> | <Korean name…>` `<type>` must be one of: pharmacy_envelope, receipt, utility_bill, other…"*
- Pharmacy read — *"Read this Korean pharmacy envelope photo. Return ONLY one JSON object, no markdown: `{"pharmacy_ko":…,"medications":[…],"directions":…,"take_until":"YYYY-MM-DD","take_until_evidence":…,"amount_krw":…,"amount_evidence":…,"amount_label_ko":…,"unclear":…}` Rules: copy Korean exactly as printed; if a value is not visible write null… Never guess a number or a date."*
- Zoomed re-read — *"This is the bottom part of a Korean receipt. One printed line is about exchange or refund (it contains the Korean word 환불). Copy that full line exactly in Korean and give the number of days as an integer. Return ONLY JSON…"*

The 850M model follows a **small** JSON shape far more reliably than one big nested schema, which is why the agent asks one small question at a time and re-asks a zoomed crop whenever the rules flag doubt.

## Results

**→ [`RESULTS.md`](RESULTS.md)** — the three required examples (including one blurry photo), each with the image, what we expected, the **original model answer**, and the **final result** with every correction labelled.

| Example | Input | What | By when | How much | Corrections |
|---|---|---|---|---|---|
| 1 | 약봉투 · pharmacy envelope (sharp) | 아세트아미노펜정 500mg · 아목시실린캡슐 250mg · 1일 3회 식후 30분 | **2026-12-20** · take until | **₩8,400** · amount paid | issuer + 1 medicine fixed by zoom re-read; 1 medicine by manual correction |
| 2 | 영수증 · receipt (sharp) | 푸른문구사 · 3 items | **2027-01-02** · return deadline (app-derived: purchase 2026-12-19 + 14 days) | **₩20,000** · total paid | return-policy line fixed by zoom re-read (full photo hallucinated it); 1 item by manual correction |
| 3 | 공과금 고지서 · gas bill (**blurry**) | 도시가스 요금 납부 고지서 · 2026년 11월분 · 사용량 32 m³ | **2026-12-31** · payment due | **₩42,380** · amount due | none — the soft photo triggered a zoomed re-read and both reads agreed |

Canonical run (2026-12-21, fixed `--today 2026-12-21`): `python scripts/reproduce_results.py --serve --today 2026-12-21`.
Machine-readable results: `results/*.json` (pipeline output) and `results/final/*.json` (after the labelled manual corrections); verbatim transcripts: `results/raw/*.txt`.

## Quick start

Tested on **Debian 13, 4 vCPU (AMD EPYC), 4 GB RAM, no GPU** — the whole demo runs on CPU.

```bash
git clone https://github.com/gyubinh001/seenote.git
cd seenote

# 1) one-time setup (~600 MB, free, no account): llama.cpp b13565 CPU build + VisionPsy2-850M GGUF
bash scripts/setup.sh

# 2) web app (starts the local VisionPsy2 server too) → http://127.0.0.1:8000
python -m seenote.web --serve --today 2026-12-21

# or CLI (start the server in another terminal with: bash scripts/serve.sh)
python -m seenote analyze samples/01_pharmacy_envelope.jpg --today 2026-12-21
python -m seenote analyze samples/03_gas_bill_blurry.jpg --json --out /tmp/bill.json

# 3) reproduce the three RESULTS.md examples (+ raw answers + crops)
python scripts/reproduce_results.py --serve --today 2026-12-21

# 4) tests (30 unit + pipeline tests with a scripted model — no model download needed)
pip install -r requirements.txt && pytest -q
```

**Model version / device / settings.** VisionPsy2-850M (`qvac/VisionPsy2-850M-GGUF`, `VisionPsy2-850M-q4_k_m-imat.gguf` 464 MB + `mmproj-VisionPsy2-850M-q8.gguf` 114 MB), upstream llama.cpp `b13565` `llama-server`, CPU-only (`-ngl 0 -t 4`), context 3072, `--image-min-tokens 512 --image-max-tokens 1024`, `--jinja --reasoning off`, greedy decoding (`temperature 0`). About **25–36 s per document** on 4 CPU threads (~10–14 s per VisionPsy2 call).

**Small-box notes you may need** (this is what `scripts/serve.sh` already does):

- The test container caps the data segment at 2 GB (`ulimit -d`) and has 4 GB RAM. With the default server settings (multiple slots, prompt-cache reuse, 32 context checkpoints) llama-server swallowed >2 GB after ~5 multimodal requests and was SIGKILLed. `scripts/serve.sh` therefore uses one slot, no prompt-cache reuse, no idle-slot snapshots, no context checkpoints (`-np 1 --no-cache-prompt --cache-ram 0 -ctxcp 0`), which keeps it around 1.2–1.4 GB.
- On that box llama-server is reliable for about 7 multimodal requests per process. `python -m seenote.web --serve` and `scripts/reproduce_results.py --serve` start a **fresh server per document** (≈10 s); on a normal workstation pass `--no-restart` and one server handles everything.
- `scripts/setup.sh` fetches `libgomp.so.1` automatically if a bare Debian/Ubuntu image is missing it.
- On machines without a Korean font, `samples/generate_samples.py` expects Noto Sans CJK KR at `/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf` (any Noto Sans KR works; edit the two paths at the top). The shipped `samples/*.jpg` need no font.

## Repository layout

```
seenote/
├── seenote/
│   ├── agent.py         the pipeline: photo check → triage → read → validate → zoom re-read → compose
│   ├── prompts.py       every prompt sent to VisionPsy2, verbatim
│   ├── client.py        HTTP client for llama-server (image first, non-thinking)
│   ├── parse.py         lenient JSON parsing for a small model (`20,000`, fences, "null")
│   ├── normalize.py     Korean dates/ranges/won → ISO dates and integer won
│   ├── imageqa.py       Laplacian sharpness, brightness, crop + unsharp zoom crops (no OCR)
│   ├── correct.py       labelled manual corrections and "Looks right ✓" confirmations
│   ├── ics.py           deadline → all-day .ics event
│   ├── server.py        optional llama-server supervisor (fresh server per document)
│   ├── cli.py           python -m seenote analyze | fix | confirm | check
│   └── web.py           Flask app + JSON API (live trace polling)
├── templates/index.html, static/style.css, static/app.js   single-page UI
├── samples/             three FICTIONAL sample documents + generate_samples.py
├── results/             canonical run: *.json, final/*.json, raw/*.txt, crops/*.jpg, summary.json
├── tests/               30 tests (parse, normalize, imageqa, ics, correct, scripted pipeline)
├── scripts/             setup.sh · serve.sh · reproduce_results.py
├── docs/                screens/, FORM_ANSWERS.md, DEMO_SCRIPT.md, dorahacks-registration-proof.png
├── RESULTS.md           the Everyday-apps results file the hackathon asks for
└── README.md
```

## Reproducing and what is deterministic

- The three sample photos are **synthetic and fictional** — generated by `samples/generate_samples.py` (invented names, shops, numbers; no real document or person). They are committed so the run starts from identical pixels.
- Decoding is greedy (`temperature 0`) with fixed prompts and fixed `--today`. Even so, CPU matmul reduction across 4 threads can shift a close logit: between reruns the 850M model occasionally swaps a look-alike Korean character (e.g. 볼펜↔불펜, 캡슐↔캡솔) or reads a date differently. Every run records its verbatim answers in `results/raw/*.txt` and `results/*.json`, so what you reproduce can be compared line by line with `RESULTS.md`. The scripted pipeline tests in `tests/test_agent_pipeline.py` replay the recorded answers and are fully deterministic (`pytest -q`).
- `results/final/*.json` are copies of the canonical pipeline output after **labelled manual corrections** — the same edits the UI records when a person checks the photo (`manual_corrections[]` keeps what VisionPsy2 originally said).

## Limitations (also see RESULTS.md)

- **Korean small print at 1024 visual tokens**: the 850M model confuses visually similar Hangul (볼펜→불펜, 캡슐→캡솔) and still occasionally misreads a short shop name on the full photo; the 1.4–1.8× crop re-read fixes some of these, not all — the UI marks every disagreement "Two readings — check".
- **Multiple dates on one page**: an unguided one-shot prompt once called the end of the usage period (2026-11-30) the payment due date while quoting the right `납부기한` line; splitting the question by document type and re-reading the amount box fixed it, which is why the pipeline validates dates against their quotes and past-date sanity.
- **Only three document types are specialised** (`pharmacy_envelope`, `receipt`, `utility_bill`); anything else goes to a generic "other" read and is marked single-read.
- **CPU latency**: ~10–14 s per VisionPsy2 call means 25–36 s per document on 4 cores. It is built for one document at a time, not batch OCR.

## License

MIT — see [`LICENSE`](LICENSE). VisionPsy2 weights are Apache-2.0 from QVAC Tether; llama.cpp is MIT.
