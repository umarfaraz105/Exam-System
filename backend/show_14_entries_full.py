#!/usr/bin/env python3
"""Show full structure of the 14 entries."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import pytesseract

pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

from app.modules.timetable.ocr import OcrV2Engine  # noqa: E402 - config must run before import

pdf_path = Path("tests/fixtures/hubballi_esa_nov2025.pdf")

with open(pdf_path, "rb") as f:
    pdf_bytes = f.read()

engine = OcrV2Engine()
extracted = engine.extract(pdf_bytes)

print("=" * 80)
print("FULL STRUCTURE OF 14 EXTRACTED ENTRIES")
print("=" * 80)

for i, entry in enumerate(extracted[:3]):  # Show first 3 in detail
    print(f"\nEntry {i + 1}:")
    print(json.dumps(entry, indent=2, default=str))
