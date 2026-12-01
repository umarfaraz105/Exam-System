#!/usr/bin/env python3
"""Test render_pages function."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import pytesseract

pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

from app.modules.timetable.ocr import render_pages  # noqa: E402 - config must run before import

pdf_path = Path("tests/fixtures/hubballi_esa_nov2025.pdf")

with open(pdf_path, "rb") as f:
    pdf_bytes = f.read()

print("Rendering pages...")
images = render_pages(pdf_bytes, dpi=300)
print(f"Rendered {len(images)} images")

for i, img in enumerate(images):
    print(f"  Page {i}: {img.size}")
