"""Overlay security controls S1-S8 on the architecture diagram (page 2 of the use-case PDF).

The original PDF is never modified: a copy is written to docs/. Existing boxes, arrows and layout are untouched;
only badges, one dashed gateway outline, a small legend and a controls panel (in the page's blank area) are added.
"""
import sys
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "RFP_Responder_usecase.pdf"
OUT = ROOT / "docs"

TEAL = (0.059, 0.616, 0.580)
DARK = (0.043, 0.420, 0.392)
PALE_GREEN = (0.851, 0.949, 0.902)
PALE_BLUE = (0.918, 0.957, 0.984)
NAVY = (0.043, 0.145, 0.271)

# (id, anchor corner x, y) on the existing boxes (points, taken from the PDF's own drawings)
BADGES = [
    ("S1", 129, 73), ("S1", 129, 150),      # RFP uploaded + Sources
    ("S2", 239, 73),                         # Extract and classify
    ("S5", 342, 73),                         # Draft cited sections
    ("S6", 448, 73),                         # Consultant review
    ("S8", 543, 73),                         # Response pack
    ("S3", 342, 150),                        # Shared harness (security gateway)
    ("S4", 274, 171),                        # Shared index chip
    ("S7", 448, 150),                        # Feedback loop
]

CONTROLS = [
    ("S1", "Classify and handle securely",
     "RFP upload and sources: every document is labelled MOCK, PUBLIC or CONFIDENTIAL_INTERNAL (unknown = confidential). "
     "Type, size and content checks; confidential originals live only in the access-restricted private_data folder."),
    ("S2", "Validate and detect",
     "Extract and classify: file validation, then a scan for secrets, personal data, confidentiality markings and text that matches "
     "registered confidential documents. Any finding raises the classification and blocks external AI."),
    ("S3", "Security gateway (default-deny)",
     "Shared GenAI harness: every AI request passes one gateway. Only MOCK, PUBLIC or approved-sanitized content may leave; "
     "confidential, unknown, embedding-derived or fingerprint-matching content is blocked. Metadata-only audit log."),
    ("S4", "Separate stores, local indexing",
     "Shared index: public/mock and confidential knowledge are two separate stores that refuse each other's data. Confidential "
     "documents are extracted, embedded and indexed locally only; deletion removes originals, text and vectors."),
    ("S5", "Sanitized generation only",
     "Draft cited sections: only approved public, mock or sanitized content reaches an external model. Replies are validated "
     "(JSON shape, no unsupported claims); the offering-fit analysis itself runs locally."),
    ("S6", "Authorized, audited review",
     "Consultant review: confidential evidence is shown only to an authorized local reviewer (PIN if set, 30-minute expiry), "
     "on screen only. Access and every accept, edit or reject decision are logged with the reason."),
    ("S7", "Filter feedback",
     "Feedback loop: confidential-derived feedback is never reused or sent to AI. Reviewers add a separate sanitized note that is "
     "checked against confidential text before storing, and again before every reuse."),
    ("S8", "Safe export",
     "Response pack: only approved content is exported. Original confidential documents, raw extracted text and embeddings cannot "
     "be exported, and the final text is scanned for confidential matches before saving."),
]


def badge(page, label, cx, cy, r=7.0):
    page.draw_circle((cx, cy), r, color=TEAL, fill=PALE_GREEN, width=1.0)
    w = pymupdf.get_text_length(label, fontname="hebo", fontsize=6.2)
    page.insert_text((cx - w / 2, cy + 2.2), label, fontname="hebo", fontsize=6.2, color=DARK)


def shield(page, x, y, s=9, fill=PALE_GREEN):
    pts = [(x, y), (x + s, y), (x + s, y + s * 0.55), (x + s / 2, y + s * 1.15), (x, y + s * 0.55)]
    page.draw_polyline(pts + [pts[0]], color=TEAL, fill=fill, width=0.9, closePath=True)
    page.draw_line((x + s * 0.25, y + s * 0.5), (x + s * 0.45, y + s * 0.7), color=DARK, width=1.0)
    page.draw_line((x + s * 0.45, y + s * 0.7), (x + s * 0.78, y + s * 0.28), color=DARK, width=1.0)


def main():
    OUT.mkdir(exist_ok=True)
    doc = pymupdf.open(SRC)
    page = doc[1]

    # dashed gateway outline around the Shared harness (existing box untouched)
    page.draw_rect((142, 150, 348, 215), color=TEAL, width=1.3, dashes="[3 2] 0", fill=None)

    for label, x, y in BADGES:
        badge(page, label, x, y)

    # small legend in the empty area under "Response pack"
    page.draw_rect((466, 150, 546, 200), color=TEAL, fill=PALE_BLUE, width=0.8, radius=0.08)
    shield(page, 472, 156, 8)
    page.insert_text((484, 163), "Security control", fontname="hebo", fontsize=6.4, color=DARK)
    badge(page, "S#", 477, 176, 6.0)
    page.insert_text((486, 178), "see panel below", fontname="helv", fontsize=5.8, color=NAVY)
    page.insert_text((472, 192), "Input to output", fontname="helv", fontsize=5.8, color=NAVY)

    # controls panel in the blank lower part of the page
    top, bottom = 462, 800
    page.draw_rect((40, top, 555, bottom), color=TEAL, fill=PALE_BLUE, width=0.9, radius=0.015)
    shield(page, 52, top + 10, 11)
    page.insert_text((70, top + 21), "Security controls across the workflow, from input to final output",
                     fontname="hebo", fontsize=10.5, color=NAVY)
    y = top + 34
    row_h = (bottom - y - 8) / len(CONTROLS)
    for sid, name, desc in CONTROLS:
        page.draw_line((50, y - 2), (545, y - 2), color=(0.78, 0.88, 0.92), width=0.5)
        badge(page, sid, 62, y + 11, 8.0)
        page.insert_textbox((78, y + 2, 188, y + row_h - 2), name, fontname="hebo", fontsize=8, color=NAVY)
        rc = page.insert_textbox((192, y + 1, 548, y + row_h - 1), desc, fontname="helv", fontsize=7.1, color=NAVY)
        if rc < 0:
            sys.exit(f"text overflow in row {sid}: {rc}")
        y += row_h
    page.insert_text((50, bottom - 3), "Encryption at rest is provided by BitLocker / approved disk encryption, not by application code.",
                     fontname="heit", fontsize=6.4, color=DARK)

    pdf_path = OUT / "RFP_Responder_usecase_with_security.pdf"
    doc.save(pdf_path)
    page.get_pixmap(dpi=150).save(OUT / "architecture_with_security.png")
    print("written", pdf_path)


if __name__ == "__main__":
    main()
