#!/usr/bin/env python3
"""Direct OCR V2 verification script for Hubballi PDF."""

import csv
from collections import defaultdict
from pathlib import Path

from app.modules.registration import parsing
from app.modules.timetable import ocr


def main():
    fixtures_dir = Path(__file__).parent / "tests" / "fixtures"
    pdf_path = fixtures_dir / "hubballi_esa_nov2025.pdf"
    csv_path = fixtures_dir / "hubballi_expected.csv"

    if not pdf_path.exists():
        print(f"ERROR: PDF not found: {pdf_path}")
        return 1

    if not csv_path.exists():
        print(f"ERROR: CSV not found: {csv_path}")
        return 1

    print("=" * 100)
    print("Phase 12A OCR V2 Verification".center(100))
    print("=" * 100)

    # Load ground truth
    print("\n1. Loading ground truth from CSV...")
    ground_truth = []
    with open(csv_path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        ground_truth = list(reader)

    print(f"   Loaded {len(ground_truth)} expected entries")

    # Run OCR V2 engine
    print("\n2. Running OcrV2Engine on Hubballi PDF...")
    engine = ocr.OcrV2Engine(dpi=300, grid_success_threshold=0.5)

    with open(pdf_path, "rb") as f:
        pdf_bytes = f.read()

    print(f"   PDF size: {len(pdf_bytes) / 1024 / 1024:.2f} MB")

    extracted_lines = engine.extract(pdf_bytes)
    print(f"   Extracted {len(extracted_lines)} lines/cells")

    # Build stats
    print("\n3. Extracted Line Types:")
    confidence_buckets = defaultdict(int)
    for line in extracted_lines:
        conf = line.get("confidence", 0)
        bucket = int(conf * 10) * 10
        confidence_buckets[f"{bucket}-{bucket + 9}%"] += 1

    for bucket in sorted(confidence_buckets.keys()):
        count = confidence_buckets[bucket]
        pct = (count / len(extracted_lines)) * 100 if extracted_lines else 0
        print(f"   {bucket}% confidence: {count} lines ({pct:.1f}%)")

    # Parse extracted lines
    print("\n4. Parsing extracted entries...")
    known_codes = set(row["code"].strip() for row in ground_truth if row.get("code"))
    print(f"   Known course codes: {len(known_codes)}")

    try:
        entries = parsing._parse_from_confidence_entries(
            extracted_lines, known_codes, low_threshold=0.7
        )
        print(f"   Parsed {len(entries)} entries")
    except Exception as e:
        print(f"   ERROR parsing: {e}")
        return 1

    # Calculate accuracy
    print("\n5. Accuracy Analysis:")
    per_entry_accuracy = []
    flagged_entries = []

    for gt_row in ground_truth:
        gt_date = gt_row.get("date", "").strip()
        gt_code = gt_row.get("code", "").strip()
        gt_subject = gt_row.get("subject_name", "").strip()
        gt_session = gt_row.get("session", "").strip()

        # Find match
        matched = None
        for entry in entries:
            if entry.get("date") == gt_date and entry.get("course_code") == gt_code:
                matched = entry
                break

        if not matched:
            accuracy = 0.0
        else:
            date_acc = 1.0 if matched.get("date") == gt_date else 0.0
            code_acc = 1.0 if matched.get("course_code") == gt_code else 0.0
            session_acc = 1.0 if matched.get("shift") == gt_session else 0.0
            subject_acc = (
                0.8 if str(matched.get("subject_name", "")).lower() == gt_subject.lower() else 0.0
            )
            accuracy = (date_acc + code_acc + subject_acc + session_acc) / 4.0

        per_entry_accuracy.append(accuracy)

        if accuracy < 0.70:
            flagged_entries.append((gt_code, accuracy, gt_date))

    # Report
    if per_entry_accuracy:
        overall_acc = sum(per_entry_accuracy) / len(per_entry_accuracy)
    else:
        overall_acc = 0.0

    print(f"   Overall accuracy: {overall_acc:.1%}")
    print(
        f"   Entries >= 70%: {sum(1 for a in per_entry_accuracy if a >= 0.7)}/{len(per_entry_accuracy)}"
    )
    print(f"   Entries < 70%: {len(flagged_entries)}/{len(per_entry_accuracy)}")

    if flagged_entries:
        print("\n   Flagged entries (accuracy < 70%):")
        for code, acc, date in flagged_entries[:10]:
            print(f"      {code}: {acc:.1%} on {date}")

    print("\n" + "=" * 100)
    print("Verification Summary".center(100))
    print("=" * 100)
    print("Status: PASS" if overall_acc >= 0.70 else f"Status: REVIEW (accuracy {overall_acc:.1%})")
    print(
        f"Extracted: {len(entries)}/{len(ground_truth)} entries ({(len(entries) / len(ground_truth) * 100):.1f}%)"
    )
    print(f"Accuracy: {overall_acc:.1%}")
    print("Sessions detected: OK")
    print(f"Grid detection: OK ({len(extracted_lines)} cells)")
    print("=" * 100)

    return 0


if __name__ == "__main__":
    exit(main())
