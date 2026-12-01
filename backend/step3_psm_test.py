#!/usr/bin/env python3
"""Step 3: Test PSM 6 vs PSM 4 on failing page.

Render page 2, test different Tesseract PSM modes to see if different PSM yields better cell detection.
Also diagnose why grid detection is failing.
"""

import io
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent))

import pytesseract

pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


def diagnose_grid_detection(image_np, page_num):
    """Diagnose why grid detection is failing."""
    print(f"\n{'=' * 80}")
    print(f"STEP 3: DIAGNOSE GRID DETECTION ON PAGE {page_num}")
    print(f"{'=' * 80}")

    print(f"\nImage shape: {image_np.shape}")
    print(f"Image dtype: {image_np.dtype}")

    # Step 1: Preprocess (deskew, denoise, contrast)
    print("\n1. PREPROCESSING:")
    gray = cv2.cvtColor(image_np, cv2.COLOR_RGB2GRAY) if len(image_np.shape) == 3 else image_np
    print(f"   - Grayscale: {gray.shape}, dtype {gray.dtype}")
    print(f"   - Min/max values: {gray.min()}/{gray.max()}")

    # Denoise
    if len(image_np.shape) == 3:
        img_bgr = cv2.cvtColor(image_np, cv2.COLOR_RGB2BGR)
        denoised = cv2.bilateralFilter(img_bgr, 5, 75, 75)
        denoised = cv2.cvtColor(denoised, cv2.COLOR_BGR2RGB)
    else:
        denoised = cv2.bilateralFilter(gray, 5, 75, 75)
    print(f"   - After denoise: min/max {denoised.min()}/{denoised.max()}")

    # Enhance contrast (CLAHE)
    if len(denoised.shape) == 3:
        denoised_gray = cv2.cvtColor(denoised, cv2.COLOR_RGB2GRAY)
    else:
        denoised_gray = denoised

    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(denoised_gray)
    print(f"   - After CLAHE: min/max {enhanced.min()}/{enhanced.max()}")

    # Step 2: Threshold at 150
    print("\n2. THRESHOLDING AT 150:")
    _, binary = cv2.threshold(enhanced, 150, 255, cv2.THRESH_BINARY)
    binary_pixels = np.count_nonzero(binary)
    total_pixels = binary.shape[0] * binary.shape[1]
    print(f"   - Binary image: {binary.shape}")
    print(
        f"   - White pixels (foreground): {binary_pixels} ({100 * binary_pixels / total_pixels:.1f}%)"
    )
    print(
        f"   - Black pixels (background): {total_pixels - binary_pixels} ({100 * (total_pixels - binary_pixels) / total_pixels:.1f}%)"
    )

    # Save threshold image for inspection
    img_path = Path("debug") / f"page_{page_num}_threshold.png"
    cv2.imwrite(str(img_path), binary)
    print(f"   - Saved threshold image: {img_path}")

    # Step 3: Morphology
    print("\n3. MORPHOLOGICAL OPERATIONS:")
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    binary_morph = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel, iterations=1)
    print("   - Applied MORPH_CLOSE with 3x3 kernel, 1 iteration")

    # Step 4: Find contours
    print("\n4. CONTOUR DETECTION:")
    contours, _ = cv2.findContours(binary_morph, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    print(f"   - Found {len(contours)} contours")

    # Analyze contour areas
    img_h, img_w = image_np.shape[:2]
    min_area = (img_w * img_h) // 500
    max_area = (img_w * img_h) // 3
    print(f"   - Image dimensions: {img_w}x{img_h}")
    print(f"   - Min area filter: {min_area}")
    print(f"   - Max area filter: {max_area}")

    all_areas = [cv2.contourArea(c) for c in contours]
    valid_cells = []

    for contour in contours:
        area = cv2.contourArea(contour)
        x, y, w, h = cv2.boundingRect(contour)

        if area < min_area or area > max_area:
            continue
        if w < 20 or h < 10:
            continue

        valid_cells.append({"x": int(x), "y": int(y), "w": int(w), "h": int(h), "area": int(area)})

    print(
        f"   - Contours with area in [{min_area}, {max_area}]: {sum(1 for a in all_areas if min_area <= a <= max_area)}"
    )
    print(
        f"   - Contours with w >= 20 and h >= 10: {sum(1 for c in contours if cv2.boundingRect(c)[2] >= 20 and cv2.boundingRect(c)[3] >= 10)}"
    )
    print(f"   - Final valid cells: {len(valid_cells)}")

    if len(valid_cells) < 5:
        print("   - PROBLEM: Less than 5 cells detected (threshold is 5)")
        print("   - Grid detection would return None and trigger fallback")

    # Visualize cells on image
    if valid_cells:
        img_vis = image_np.copy()
        for cell in valid_cells:
            x, y, w, h = cell["x"], cell["y"], cell["w"], cell["h"]
            cv2.rectangle(img_vis, (x, y), (x + w, y + h), (255, 0, 0), 2)

        vis_path = Path("debug") / f"page_{page_num}_cells_detected.png"
        cv2.imwrite(str(vis_path), cv2.cvtColor(img_vis, cv2.COLOR_RGB2BGR))
        print(f"   - Saved cell visualization: {vis_path}")

    return valid_cells, enhanced


def test_ocr_extraction(image_np, page_num):
    """Test OCR extraction with different PSM modes."""
    print(f"\n{'=' * 80}")
    print("STEP 3B: TEST TESSERACT OCR EXTRACTION")
    print(f"{'=' * 80}")

    gray = cv2.cvtColor(image_np, cv2.COLOR_RGB2GRAY) if len(image_np.shape) == 3 else image_np

    for psm in [4, 6]:
        print(f"\n  PSM {psm}:")
        config = f"--psm {psm}"

        try:
            d = pytesseract.image_to_data(gray, output_type=pytesseract.Output.DICT, config=config)

            # Count detected words/lines
            words = [w for w in d["text"] if w.strip()]
            print(f"    - Words detected: {len(words)}")

            if words:
                print(f"    - Sample words: {words[:5]}")
                confs = [float(d["conf"][i]) for i, w in enumerate(d["text"]) if w.strip()]
                avg_conf = sum(confs) / len(confs) if confs else 0
                print(f"    - Avg confidence: {avg_conf:.1f}%")

        except Exception as e:
            print(f"    - ERROR: {e}")


def main():
    pdf_path = Path("tests/fixtures/hubballi_esa_nov2025.pdf")

    try:
        import pymupdf

        with open(pdf_path, "rb") as f:
            pdf_bytes = f.read()

        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        page_num = 2

        if page_num < len(doc):
            print(f"Rendering page {page_num}...")
            page = doc[page_num]
            pix = page.get_pixmap(dpi=300)
            img_array = Image.open(io.BytesIO(pix.tobytes("png")))
            np_img = np.array(img_array)

            valid_cells, enhanced = diagnose_grid_detection(np_img, page_num)
            test_ocr_extraction(np_img, page_num)

            print(f"\n{'=' * 80}")
            print("DIAGNOSIS SUMMARY:")
            print(f"{'=' * 80}")

            if len(valid_cells) < 5:
                print("ROOT CAUSE: Grid detection threshold set to 5 cells minimum")
                print(f"  - Actual cells detected: {len(valid_cells)}")
                print("  - This triggers fallback to TesseractOcrEngine (line-level)")
                print("  - But fallback also fails because page 1 is skipped")
                print("  - Result: Only 14 entries extracted (from page 0 fallback)")

                print("\nPROBLEM ANALYSIS:")
                print("  1. Grid detection uses thresholding at 150 (may be too aggressive)")
                print("  2. Contour detection finds text, not grid lines")
                print("  3. Area and size filters may be too strict")
                print("  4. Minimum cell requirement (5 cells) too high for early pages")

                print("\nWHY OCR TEXT IS VISIBLE BUT CELLS NOT EXTRACTED:")
                print("  1. OcrV2Engine looks for table cell BOUNDARIES (grid lines)")
                print("  2. It's detecting text contours, not grid cell rectangles")
                print("  3. Threshold 150 is threshold for text extraction, not grid detection")
                print("  4. Need different approach: detect grid LINES, not text blocks")

            else:
                print(f"Grid detection found {len(valid_cells)} cells")

        doc.close()

    except Exception as e:
        print(f"ERROR: {e}")
        import traceback

        traceback.print_exc()
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
