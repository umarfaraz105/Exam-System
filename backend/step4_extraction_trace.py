#!/usr/bin/env python3
"""Step 4: Trace extraction to find exact failure point."""

import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import pytesseract

pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


def trace_extraction():
    """Trace OcrV2Engine extraction step by step."""
    print("=" * 80)
    print("STEP 4: TRACE EXTRACTION FAILURE")
    print("=" * 80)

    import numpy as np
    import pymupdf

    from app.modules.timetable.ocr import OcrV2Engine

    pdf_path = Path("tests/fixtures/hubballi_esa_nov2025.pdf")

    with open(pdf_path, "rb") as f:
        pdf_bytes = f.read()

    # Create engine with detailed logging
    engine = OcrV2Engine(dpi=300, grid_success_threshold=0.5)

    print("\nEngine config:")
    print(f"  - DPI: {engine.dpi}")
    print(f"  - Grid success threshold: {engine.grid_success_threshold}")
    print(f"  - Min cells required: {int(engine.grid_success_threshold * 5)}")

    # Open PDF
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    print("\nPDF info:")
    print(f"  - Total pages: {doc.page_count}")

    out_entries = []

    for page_num, page in enumerate(doc):
        print(f"\n--- PAGE {page_num} ---")

        # Fix 10: Skip page 0
        if page_num == 0:
            print("  SKIPPED (page 0 - circular)")
            continue

        # Render page
        print(f"  Rendering at {engine.dpi} DPI...")
        pix = page.get_pixmap(dpi=engine.dpi // 72)

        from PIL import Image

        img = Image.open(io.BytesIO(pix.tobytes("png")))
        np_img = np.array(img)
        print(f"  Image shape: {np_img.shape}")

        # Extract red channel
        np_img_red = engine._extract_red_channel(np_img)
        print(f"  Red channel extracted: {np_img_red.shape}")

        # Detect grid
        print("  Detecting grid...")
        cells = engine._detect_grid(np_img)
        print(f"  Grid detection result (normal): {len(cells) if cells else None} cells")

        if cells is None:
            print("  Trying red-enhanced image...")
            cells = engine._detect_grid(np_img_red)
            print(f"  Grid detection result (red): {len(cells) if cells else None} cells")

        # Check threshold
        if cells is None:
            print("  Grid detection FAILED (cells is None)")
            print("  ACTION: Skip page and continue")
            continue

        min_cells = int(engine.grid_success_threshold * 5)
        print(f"  Cells detected: {len(cells)}, min required: {min_cells}")

        if len(cells) < min_cells:
            print(f"  BELOW threshold! ({len(cells)} < {min_cells})")
            print("  ACTION: Skip page and continue")
            continue

        print("  ABOVE threshold, proceeding with extraction")

        # Carry down dates
        cells = engine._carry_down_dates(cells)
        print(f"  After carry-down: {len(cells)} cells")

        # Extract each cell
        page_entries = 0
        for cell_idx, cell in enumerate(cells):
            x, y, w, h = cell["x"], cell["y"], cell["w"], cell["h"]

            # Bounds check
            y_start = max(0, y)
            y_end = min(np_img.shape[0], y + h)
            x_start = max(0, x)
            x_end = min(np_img.shape[1], x + w)

            if y_end <= y_start or x_end <= x_start:
                print(f"    Cell {cell_idx}: INVALID bounds, skipped")
                continue

            cell_image = np_img[y_start:y_end, x_start:x_end]

            if cell_image.size == 0:
                print(f"    Cell {cell_idx}: EMPTY image, skipped")
                continue

            # Determine PSM
            psm = engine._determine_psm(cell.get("text", ""))

            # Extract
            cell_result = engine._extract_cell(cell_image, psm=psm)

            text = cell_result.get("text", "").strip()
            conf = cell_result.get("confidence", 0)

            print(f"    Cell {cell_idx}: PSM {psm}, text='{text[:30]}...', conf={conf:.2f}")

            cell_result["cell_position"] = {
                "page": page_num,
                "cell_index": cell_idx,
                "bbox": {"x": int(x), "y": int(y), "w": int(w), "h": int(h)},
            }

            out_entries.append(cell_result)
            page_entries += 1

        print(f"  Page {page_num} extracted: {page_entries} entries")

    doc.close()

    print(f"\n{'=' * 80}")
    print("FINAL RESULTS:")
    print(f"{'=' * 80}")
    print(f"Total entries extracted: {len(out_entries)}")

    if len(out_entries) < 5:
        print("\nBELOW 5 ENTRIES - would trigger fallback to TesseractOcrEngine")
        print("Fallback would re-process PDF with line-level OCR (not grid-based)")

    # Show first few entries
    if out_entries:
        print("\nFirst 3 entries:")
        for i, entry in enumerate(out_entries[:3]):
            print(f"  {i}: {entry.get('text', '')[:50]}")

    return len(out_entries)


if __name__ == "__main__":
    try:
        count = trace_extraction()
        sys.exit(0 if count > 5 else 1)
    except Exception as e:
        print(f"\nERROR: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)
