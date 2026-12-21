# Demo video script — SeeNote (1:51, English, 1920×1080)

Public video: **https://youtu.be/zHELvVvH3Xw** (YouTube, channel Gyubin Hwang, 게시 2026-12-21)
Local file: `/workspace/video-seenote/seenote-demo.compact.mp4` (22.8 MB; source `seenote-demo.mp4` 48 MB)
Assets: `/workspace/video-seenote/` — `shots/` (Playwright screenshots of the live app at 1920×1080), `runs/` (the run JSONs captured during the recording), `audio/` (edge-tts narration, voice `en-US-GuyNeural`, rate +10%), `script.json`, `build_video.py`.

Everything on screen is a **live run** of `python -m seenote.web --serve --today 2026-12-21` on this CPU box, captured with Playwright on 2026-12-21 21:27–21:29 KST (`capture_log.json`): the three samples were clicked in order and the fixes / confirmations were clicked in the UI. The run produced the same corrections described in RESULTS.md.

## Shot list / narration

| Time | Shots | Narration |
|---|---|---|
| 0:00–0:11 | title card → app landing | "Every pharmacy envelope, receipt and utility bill asks three things: what is it, by when, and how much. SeeNote answers all three from a photo, with VisionPsy2 running locally." |
| 0:11–0:44 | progress (photo check + VisionPsy2 steps) → pharmacy result cards → photo + zoom crops (hover header ROI) → after manual fix + issuer confirm → trace with prompt/raw answer | "Start with the pharmacy envelope. OpenCV checks the photo: sharpness 1256, well above the soft threshold of 600. VisionPsy2 says what kind of document it is, then reads the medicines, directions and amount, each with the Korean line it copied. The shop name first came back as han-sal, one year old, but this pharmacy is haet-sal, sunshine. SeeNote enlarged the header and asked again: sunshine. The readings disagree, so the field asks you to check. A person fixes one vowel against the photo, labelled a manual correction." |
| 0:44–1:17 | receipt progress → receipt result → bottom crop highlighted → after "Looks right ✓" + 불펜→볼펜 fix → trace | "On the receipt, the full photo invented a return policy: refunds are not possible for previous transactions. The rule check saw no days, so the agent enlarged the bottom of the receipt and asked again. Now VisionPsy2 read the printed line: exchange or refund within 14 days of purchase. SeeNote does the arithmetic: December 19th plus 14 days is January 2nd. Press looks right to confirm, and it becomes a calendar file. And ball-pen with the wrong vowel? Fixed as a labelled manual correction." |
| 1:17–1:41 | gas bill progress (sharpness 158 soft) → bill result (✓ verified chips) → amount-box crop highlighted + zoom list | "Then the tricky case: an out-of-focus gas bill, with glare and a fold shadow over the amount box. Before VisionPsy2 reads anything, the photo check measures sharpness: 158, far below 600, so SeeNote insists on a zoomed re-read of the amount box. Both reads agree: 42,380 won, due December 31st, verified. When they disagree, it shows both and asks." |
| 1:41–1:51 | closing card (Try it / Reproduce it / Read the evidence) | "Every prompt, raw answer and crop stays in the trace and in RESULTS.md. MIT licensed, thirty tests, no cloud and no key. One command reproduces all runs." |

## What the capture run showed (from `capture_log.json`)

| Sample | Run id | Model result before edits | UI actions recorded |
|---|---|---|---|
| 01 pharmacy | `261221-212732-c619` (36.1 s) | issuer `한살약국` → zoom `햇살약국`; meds photo `아세티아미노펜정 / 아목시실린캡솔` → zoom `아세트아미노펜정 / 아목시실린캡솔`; take_until 2026-12-20 verified; ₩8,400 single | fix item 2 `아목시실린캡솔` → `아목시실린캡슐` (manual correction); confirm issuer |
| 02 receipt | `261221-212814-502e` (26.3 s) | return rule photo `이전 거래에서 환불이 불가능` → zoom `교환·환불은 구입일로부터 14일 이내` (14 days) → deadline 2027-01-02 (derived); total ₩20,000 | fix item 2 `불펜` → `볼펜` (manual correction); confirm deadline ("Looks right ✓") |
| 03 gas bill (blurry) | `261221-212856-29d8` (31.4 s) | sharpness 158.4 soft → zoom box re-read: ₩42,380 and 2026-12-31 both agree → verified; usage 32 m³ | none needed |

Rebuild the video:

```bash
cd /workspace/video-seenote
python3 tts.py          # edge-tts narration clips (timing.json)
python3 build_video.py  # shots + narration -> seenote-demo.mp4 (110.3 s)
```
