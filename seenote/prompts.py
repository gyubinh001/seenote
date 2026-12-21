"""Every prompt SeeNote sends to VisionPsy2-850M, verbatim.

All prompts are short, ask for ONE small JSON object (or one line), and forbid
guessing. The 850M model follows this small shape far more reliably than one
big nested schema, which is why the agent splits the job into stages:
triage -> type-specific read -> zoomed re-read of a cropped region.
"""

TRIAGE_PROMPT = """Look at this photo of a Korean household document. Answer on ONE line in exactly this format:
<type> | <Korean name of the shop, pharmacy or company>
<type> must be one of: pharmacy_envelope, receipt, utility_bill, other. Copy the Korean name exactly as printed. No other text."""

DOC_TYPES = ("pharmacy_envelope", "receipt", "utility_bill", "other")

DOC_TYPE_LABELS = {
    "pharmacy_envelope": ("Pharmacy envelope", "약봉투"),
    "receipt": ("Receipt", "영수증"),
    "utility_bill": ("Utility bill", "공과금 고지서"),
    "other": ("Document", "문서"),
}

# --------------------------------------------------------------------------- #
# Stage 2 — type-specific field reading on the full photo
# --------------------------------------------------------------------------- #
EXTRACT_PROMPTS = {
    "utility_bill": """Read this Korean utility bill photo. Return ONLY one JSON object, no markdown:
{"issuer_ko":"the utility company name printed at the top, e.g. 푸른도시가스","bill_title":"the Korean document title, e.g. 도시가스 요금 납부 고지서","billing_month":"e.g. 2026년 11월분","usage":"e.g. 32 m³","amount_krw":integer,"amount_evidence":"exact Korean text incl. the number","amount_label_ko":"label printed next to the number","due_date":"YYYY-MM-DD","due_date_evidence":"exact Korean text incl. the date","unclear":"field names you could not read, or empty string"}
Rules: copy Korean exactly as printed; if a value is not visible write null and put its field name in unclear. Never guess a number or a date.""",

    "pharmacy_envelope": """Read this Korean pharmacy envelope photo. Return ONLY one JSON object, no markdown:
{"pharmacy_ko":"Korean pharmacy name","medications":["medication name and strength"],"directions":"how to take it, e.g. 1일 3회 · 식후 30분","days_supply":integer or null,"take_until":"YYYY-MM-DD","take_until_evidence":"exact Korean text showing the take period","amount_krw":integer,"amount_evidence":"exact Korean text incl. the number","amount_label_ko":"label printed next to the number","unclear":"field names you could not read, or empty string"}
Rules: copy Korean exactly as printed; if a value is not visible write null and put its field name in unclear. Never guess a number or a date.""",

    "receipt": """Read this Korean receipt photo. Return ONLY one JSON object, no markdown:
{"merchant_ko":"Korean shop name","purchase_date":"YYYY-MM-DD","purchase_date_evidence":"exact Korean text showing the date","items":["item name and price"],"total_krw":integer,"total_evidence":"exact Korean text incl. the number","return_rule_ko":"exact Korean sentence about exchange or refund if one is printed, else null","return_days":integer or null,"unclear":"field names you could not read, or empty string"}
Rules: copy Korean exactly as printed; if a value is not visible write null and put its field name in unclear. Never guess a number or a date.""",

    "other": """Read this Korean document photo. Return ONLY one JSON object, no markdown:
{"issuer_ko":"Korean name of the organisation or shop","what_ko":"what this document is, short Korean","key_date":"YYYY-MM-DD or null","key_date_evidence":"exact Korean text","amount_krw":integer or null,"amount_evidence":"exact Korean text","unclear":"field names you could not read, or empty string"}
Rules: copy Korean exactly as printed; never guess a number or a date.""",
}

# --------------------------------------------------------------------------- #
# Stage 4 — zoomed re-reads on a cropped, enlarged, lightly sharpened region
#   region boxes are (x0, y0, x1, y1) as fractions of the image
# --------------------------------------------------------------------------- #
ZOOM_REGIONS = {
    "pharmacy_envelope": {
        "header": (0.00, 0.00, 1.00, 0.20),
        "body": (0.00, 0.42, 1.00, 0.75),
        "amount": (0.02, 0.75, 1.00, 0.93),
    },
    "receipt": {
        "bottom": (0.02, 0.66, 0.98, 0.79),
        "totals": (0.02, 0.48, 0.98, 0.67),
    },
    "utility_bill": {
        "box": (0.03, 0.46, 0.97, 0.72),
    },
}

ZOOM_PROMPTS = {
    "pharmacy_header": """This is a zoomed crop of the top of a Korean pharmacy envelope. Read the pharmacy name exactly as printed, character by character. Return ONLY JSON: {"pharmacy_ko":"...","tel":"..."}""",
    "pharmacy_body": """This is a zoomed crop of a Korean pharmacy envelope. Read the medication names, directions and take period. Return ONLY JSON: {"medications":["name and strength"],"directions":"...","days_supply":integer or null,"take_until":"YYYY-MM-DD or null","take_until_evidence":"exact Korean text"}""",
    "pharmacy_amount": """This is a zoomed crop of the amount box on a Korean pharmacy envelope. Return ONLY JSON: {"amount_krw":integer or null,"amount_evidence":"exact Korean text","amount_label_ko":"label printed next to the number"}""",
    "receipt_bottom": """This is the bottom part of a Korean receipt. One printed line is about exchange or refund (it contains the Korean word 환불). Copy that full line exactly in Korean and give the number of days as an integer. Return ONLY JSON: {"return_rule_ko":"the full Korean line","return_days":integer or null}""",
    "receipt_totals": """This is a zoomed crop of the totals on a Korean receipt. Return ONLY JSON: {"total_krw":integer,"total_evidence":"exact Korean text incl. the number"}""",
    "utility_bill_box": """This is a zoomed crop of the amount box on a Korean gas bill. Return ONLY JSON: {"amount_krw":integer or null,"amount_evidence":"exact Korean text","amount_label_ko":"label printed next to the number","due_date":"YYYY-MM-DD or null","due_date_evidence":"exact Korean text","confident":true|false}""",
}
