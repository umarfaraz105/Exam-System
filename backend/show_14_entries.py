#!/usr/bin/env python3
"""Show the 14 extracted entries and their page."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import pytesseract

pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

from app.modules.timetable.ocr import OcrV2Engine  # noqa: E402 - config must run before import

pdf_path = Path("tests/fixtures/hubballi_esa_nov2025.pdf")

with open(pdf_path, "rb") as f:
    pdf_bytes = f.read()

print("=" * 80)
print("THE 14 EXTRACTED ENTRIES")
print("=" * 80)

engine = OcrV2Engine()
extracted = engine.extract(pdf_bytes)

print(f"\nTotal extracted: {len(extracted)}\n")

for i, entry in enumerate(extracted):
    page = entry.get("cell_position", {}).get("page", "?")
    text = entry.get("text", "")[:60]
    conf = entry.get("confidence", 0)

    print(f"{i + 1:2d}. Page {page}: {text:60s} (conf: {conf:.2f})")
