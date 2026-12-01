#!/usr/bin/env python3
"""Verify DPI rendering dimensions for page 2."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import pymupdf

pdf_path = Path("tests/fixtures/hubballi_esa_nov2025.pdf")

with open(pdf_path, "rb") as f:
    pdf_bytes = f.read()

doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
page = doc[2]  # Page 2 (index 2)

print("=" * 80)
print("DPI RENDERING TEST")
print("=" * 80)

# Test with dpi=300 directly
pix = page.get_pixmap(dpi=300)
print("\npage.get_pixmap(dpi=300):")
print(f"  pix.width = {pix.width}")
print(f"  pix.height = {pix.height}")

# Test with dpi // 72 (current buggy code)
dpi = 300
pix_buggy = page.get_pixmap(dpi=dpi // 72)
print(f"\npage.get_pixmap(dpi={dpi} // 72 = {dpi // 72}):")
print(f"  pix.width = {pix_buggy.width}")
print(f"  pix.height = {pix_buggy.height}")

doc.close()
