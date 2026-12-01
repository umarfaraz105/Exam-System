#!/usr/bin/env python3
"""Step 2: Find where extraction stops.

Print number of extracted entries per PDF page.
Compare to expected count per page from CSV.
Identify first page where extraction drops to zero.
Save raw OCR text for each page to debug/page_N.txt.
Save rendered page image for failing page as debug/page_N.png.
"""

import csv
import sys
from collections import defaultdict
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent))

from app.modules.timetable.ocr import OcrV2Engine


def load_ground_truth_by_page(csv_path):
    """Load ground truth CSV grouped by page."""
    by_page = defaultdict(list)
    with open(csv_path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            page_num = int(row["page"])
            by_page[page_num].append(row)
    return dict(sorted(by_page.items()))


def main():
    print("=" * 80)
    print("STEP 2: FIND WHERE EXTRACTION STOPS")
    print("=" * 80)

    # Load ground truth
    csv_path = Path("tests/fixtures/hubballi_expected.csv")
    expected_by_page = load_ground_truth_by_page(csv_path)

    print("\nExpected entries per page (from CSV):")
    for page, entries in expected_by_page.items():
        print(f"  Page {page:2d}: {len(entries):3d} entries")

    # Extract from PDF
    pdf_path = Path("tests/fixtures/hubballi_esa_nov2025.pdf")
    print(f"\nReading PDF from {pdf_path}")

    try:
        with open(pdf_path, "rb") as f:
            pdf_bytes = f.read()
        print(f"  PDF file: {len(pdf_bytes)} bytes")
    except Exception as e:
        print(f"  ERROR: Failed to read PDF: {e}")
        return 1

    print("\nExtracting entries using OcrV2Engine")
    try:
        engine = OcrV2Engine()
        extracted = engine.extract(pdf_bytes)
        print(f"  Total extracted: {len(extracted)} entries")
    except Exception as e:
        print(f"  ERROR: OCRv2 extraction failed: {e}")
        import traceback

        traceback.print_exc()
        return 1

    # Group extracted entries by page (from cell_position in metadata)
    extracted_by_page = defaultdict(list)
    for entry in extracted:
        if "cell_position" in entry and "page" in entry["cell_position"]:
            page_num = entry["cell_position"]["page"]
            extracted_by_page[page_num].append(entry)
        else:
            # No page info, try to assign based on order
            extracted_by_page[0].append(entry)  # Page 0 is skipped anyway

    print("\nExtracted entries per page:")
    print(f"{'Page':<6} {'Expected':<12} {'Extracted':<12} {'Status':<15}")
    print(f"{'-' * 6} {'-' * 12} {'-' * 12} {'-' * 15}")

    first_zero_page = None
    for page in sorted(set(list(expected_by_page.keys()) + list(extracted_by_page.keys()))):
        expected = len(expected_by_page.get(page, []))
        extracted_count = len(extracted_by_page.get(page, []))
        status = "✓ OK" if extracted_count > 0 else "✗ ZERO"

        if extracted_count == 0 and expected > 0 and first_zero_page is None:
            first_zero_page = page
            status = "✗ ZERO [FIRST]"

        print(f"{page:<6} {expected:<12} {extracted_count:<12} {status:<15}")

    if first_zero_page is None:
        print("\nNo pages with zero extraction found.")
    else:
        print(f"\nFirst page with zero extraction: PAGE {first_zero_page}")
        if first_zero_page > 1:
            prev_page = first_zero_page - 1
            print(
                f"  Previous page ({prev_page}): {len(extracted_by_page.get(prev_page, []))} entries extracted"
            )
        print(f"  This page ({first_zero_page}): 0 entries extracted")
        if first_zero_page + 1 in expected_by_page:
            print(f"  Expected on this page: {len(expected_by_page[first_zero_page])} entries")

    # Save raw OCR text for first failing page
    print(f"\nSaving debug information for Page {first_zero_page if first_zero_page else 2}...")

    try:
        import io

        import pymupdf
        import pytesseract
        from PIL import Image

        pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

        # Create debug directory
        debug_dir = Path("debug")
        debug_dir.mkdir(exist_ok=True)

        # Open PDF and get the target page
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        target_page_num = first_zero_page if first_zero_page else 2

        if target_page_num < len(doc):
            print(f"  Rendering page {target_page_num} at 300 DPI...")
            page = doc[target_page_num]
            pix = page.get_pixmap(dpi=300)
            img_array = Image.open(io.BytesIO(pix.tobytes("png")))

            # Save image
            img_path = debug_dir / f"page_{target_page_num}.png"
            img_array.save(img_path)
            print(f"    Saved: {img_path}")

            # Run OCR on page to get raw text
            print(f"  Running Tesseract OCR on page {target_page_num}...")
            raw_text = pytesseract.image_to_string(img_array, config="--psm 6")

            # Save raw text
            text_path = debug_dir / f"page_{target_page_num}.txt"
            with open(text_path, "w", encoding="utf-8") as f:
                f.write(raw_text)
            print(f"    Saved: {text_path}")

            # Print first 500 chars of raw OCR
            print("\n  First 500 chars of raw OCR output:")
            print(f"  {'-' * 70}")
            print(raw_text[:500])
            print(f"  {'-' * 70}")
        else:
            print(f"  ERROR: Page {target_page_num} does not exist (PDF has {len(doc)} pages)")

        doc.close()

    except Exception as e:
        print(f"  ERROR: Failed to save debug info: {e}")
        import traceback

        traceback.print_exc()

    print("\n" + "=" * 80)
    return 0


if __name__ == "__main__":
    sys.exit(main())
