"""Golden fixture test: OCRv2 on Hubballi PDF vs ground truth CSV.

Compares each OCR entry to CSV on five fields: date, weekday, code, name, time.
Reports per-entry, per-field, and per-department accuracy from a single run.
Weekday mismatch raises an alert (not a small deduction).
Lists every wrong or missing entry with its real department, date, and code.
"""

import csv
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent))

from app.modules.timetable.ocr import OcrV2Engine


def load_ground_truth(csv_path):
    """Load ground truth from CSV."""
    entries = []
    with open(csv_path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            entries.append(row)
    return entries


def normalize_field(value):
    """Normalize field for comparison."""
    if not value:
        return ""
    return str(value).strip().lower()


def compare_entry(extracted, ground_truth):
    """Compare extracted entry with ground truth on five fields.

    Fields: date, weekday, code, name (subject_name), time (start_time)
    Returns: (all_match: bool, field_results: dict)

    A field is correct only if:
    1. The extracted value exists (not empty/missing)
    2. After normalization, it matches the expected value exactly

    Missing extracted entries count as wrong on all five fields.
    """
    fields_to_check = {
        "date": ("date", "date"),
        "weekday": ("weekday", "weekday"),
        "code": ("code", "code"),
        "name": ("subject_name", "subject_name"),
        "time": ("start_time", "start_time"),
    }

    field_results = {}
    all_match = True

    for display_name, (ext_field, truth_field) in fields_to_check.items():
        ext_val = normalize_field(extracted.get(ext_field, ""))
        truth_val = normalize_field(ground_truth.get(truth_field, ""))

        # A field is correct only if extracted exists and matches after normalization
        is_correct = ext_val != "" and ext_val == truth_val

        field_results[display_name] = {
            "correct": is_correct,
            "extracted": extracted.get(ext_field, "(missing)"),
            "expected": ground_truth.get(truth_field, "(missing)"),
            "alert": (display_name == "weekday" and not is_correct),  # Weekday mismatch is alert
        }

        if not is_correct:
            all_match = False

    return all_match, field_results


def main():
    print("=" * 80)
    print("PHASE 12A GOLDEN FIXTURE TEST - HUBBALLI ESA TIMETABLE")
    print("Date: 21 November 2026")
    print("=" * 80)

    # Paths
    pdf_path = Path("tests/fixtures/hubballi_esa_nov2025.pdf")
    csv_path = Path("tests/fixtures/hubballi_expected.csv")

    print(f"\n1. Loading ground truth from {csv_path}")
    ground_truth = load_ground_truth(csv_path)
    print(f"   Loaded {len(ground_truth)} ground truth entries")

    print(f"\n2. Reading PDF from {pdf_path}")
    try:
        with open(pdf_path, "rb") as f:
            pdf_bytes = f.read()
        print(f"   PDF file: {len(pdf_bytes)} bytes")
    except Exception as e:
        print(f"   ERROR: Failed to read PDF: {e}")
        return 1

    print("\n3. Extracting entries using OcrV2Engine")
    try:
        engine = OcrV2Engine()
        extracted = engine.extract(pdf_bytes)
        print(f"   Extracted {len(extracted)} entries from PDF")
    except Exception as e:
        print(f"   ERROR: OCRv2 extraction failed: {e}")
        import traceback

        traceback.print_exc()
        return 1

    print("\n4. Comparing entries")

    # Comparison results
    per_entry_results = []
    per_field_stats = {
        "date": {"correct": 0, "total": 126},
        "weekday": {"correct": 0, "total": 126},
        "code": {"correct": 0, "total": 126},
        "name": {"correct": 0, "total": 126},
        "time": {"correct": 0, "total": 126},
    }
    per_dept_stats = {}
    all_errors = []
    false_positives = []  # Extracted entries not in ground truth

    for i, truth_entry in enumerate(ground_truth):
        dept = truth_entry["department"]

        if i < len(extracted):
            ext_entry = extracted[i]
            all_match, field_results = compare_entry(ext_entry, truth_entry)
        else:
            ext_entry = {}
            all_match = False
            field_results = {
                "date": {
                    "correct": False,
                    "extracted": "(missing)",
                    "expected": truth_entry["date"],
                    "alert": False,
                },
                "weekday": {
                    "correct": False,
                    "extracted": "(missing)",
                    "expected": truth_entry["weekday"],
                    "alert": True,
                },
                "code": {
                    "correct": False,
                    "extracted": "(missing)",
                    "expected": truth_entry["code"],
                    "alert": False,
                },
                "name": {
                    "correct": False,
                    "extracted": "(missing)",
                    "expected": truth_entry["subject_name"],
                    "alert": False,
                },
                "time": {
                    "correct": False,
                    "extracted": "(missing)",
                    "expected": truth_entry["start_time"],
                    "alert": False,
                },
            }

        per_entry_results.append(
            {
                "index": i + 1,
                "department": dept,
                "date": truth_entry["date"],
                "code": truth_entry["code"],
                "all_match": all_match,
                "field_results": field_results,
            }
        )

        # Count per-field accuracy: direct field matching (denominator always 126)
        for field_name in ["date", "weekday", "code", "name", "time"]:
            if field_results[field_name]["correct"]:
                per_field_stats[field_name]["correct"] += 1

        # Per-department accumulation
        if dept not in per_dept_stats:
            per_dept_stats[dept] = {"correct": 0, "total": 0}
        per_dept_stats[dept]["total"] += 1
        if all_match:
            per_dept_stats[dept]["correct"] += 1

        # Collect errors (all fields not matching)
        errors_for_entry = [(fname, fr) for fname, fr in field_results.items() if not fr["correct"]]
        if errors_for_entry:
            all_errors.append(
                {
                    "entry_num": i + 1,
                    "department": dept,
                    "date": truth_entry["date"],
                    "code": truth_entry["code"],
                    "subject": truth_entry.get("subject_name", "(missing)"),
                    "field_results": field_results,
                }
            )

    # Flag false positives: extracted entries beyond ground truth count
    for i in range(len(ground_truth), len(extracted)):
        ext_entry = extracted[i]
        false_positives.append(
            {
                "entry_num": i + 1,
                "text": ext_entry.get("text", "(missing)")[:60],
                "confidence": ext_entry.get("confidence", 0),
            }
        )

    # Calculate accuracy percentages
    per_entry_correct = sum(1 for r in per_entry_results if r["all_match"])
    per_entry_accuracy = (
        (per_entry_correct / len(per_entry_results) * 100) if per_entry_results else 0
    )

    per_field_accuracy = {}
    for field, stats in per_field_stats.items():
        per_field_accuracy[field] = (
            (stats["correct"] / stats["total"] * 100) if stats["total"] > 0 else 0
        )

    per_dept_accuracy = {}
    for dept in sorted(per_dept_stats.keys()):
        stats = per_dept_stats[dept]
        per_dept_accuracy[dept] = (
            (stats["correct"] / stats["total"] * 100) if stats["total"] > 0 else 0
        )

    # Print per-entry accuracy
    print("\n5. PER-ENTRY ACCURACY")
    print(f"   Entries with all 5 fields correct: {per_entry_correct}/{len(per_entry_results)}")
    print(f"   Accuracy: {per_entry_accuracy:.1f}%")

    # Print per-field accuracy
    print("\n6. PER-FIELD ACCURACY")
    for field in ["date", "weekday", "code", "name", "time"]:
        acc = per_field_accuracy[field]
        correct = per_field_stats[field]["correct"]
        total = per_field_stats[field]["total"]
        print(f"   {field:10s}: {acc:5.1f}% ({correct:3d}/{total:3d})")

    # Print per-department accuracy
    print("\n7. PER-DEPARTMENT ACCURACY")
    for dept in sorted(per_dept_accuracy.keys()):
        acc = per_dept_accuracy[dept]
        correct = per_dept_stats[dept]["correct"]
        total = per_dept_stats[dept]["total"]
        print(f"   {dept:50s}: {acc:5.1f}% ({correct:2d}/{total:2d})")

    # Print false positives
    print("\n8. FALSE POSITIVES (extracted but not in ground truth)")
    if false_positives:
        print(f"   Total false positives: {len(false_positives)}")
        for fp in false_positives:
            print(
                f"   Entry {fp['entry_num']}: '{fp['text']}' (confidence: {fp['confidence']:.2f})"
            )
    else:
        print("   None")

    # Print error list
    print("\n9. ERROR LIST")
    print(f"   Total entries with errors: {len(all_errors)}/{len(per_entry_results)}")

    if all_errors:
        print("\n   ERRORS (first 50 shown):")
        for err in all_errors[:50]:
            print(f"\n   Entry {err['entry_num']}: {err['department']}")
            print(f"   Date: {err['date']}, Code: {err['code']}, Subject: {err['subject']}")
            for fname, fr in err["field_results"].items():
                if not fr["correct"]:
                    alert_marker = " [WEEKDAY ALERT]" if fr.get("alert") else ""
                    print(
                        f"     {fname:10s}: extracted='{fr['extracted']}', expected='{fr['expected']}'{alert_marker}"
                    )

        if len(all_errors) > 50:
            print(f"\n   ... and {len(all_errors) - 50} more errors")

    # Save detailed report
    report_path = Path("tests/hubballi_golden_results.txt")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("=" * 80 + "\n")
        f.write("PHASE 12A GOLDEN FIXTURE TEST - COMPREHENSIVE RESULTS\n")
        f.write("Date: 21 November 2026\n")
        f.write("=" * 80 + "\n\n")

        f.write("SUMMARY\n")
        f.write(f"Ground truth entries: {len(per_entry_results)}\n")
        f.write(f"Extracted entries: {len(extracted)}\n")
        f.write(f"False positives: {len(false_positives)}\n")
        f.write(
            f"Per-entry accuracy: {per_entry_correct}/{len(per_entry_results)} = {per_entry_accuracy:.1f}%\n\n"
        )

        f.write("PER-ENTRY ACCURACY (all 5 fields correct)\n")
        f.write(f"Entries: {per_entry_correct}\n")
        f.write(f"Total: {len(per_entry_results)}\n")
        f.write(f"Accuracy: {per_entry_accuracy:.1f}%\n\n")

        f.write("PER-FIELD ACCURACY (denominator: 126)\n")
        for field in ["date", "weekday", "code", "name", "time"]:
            acc = per_field_accuracy[field]
            correct = per_field_stats[field]["correct"]
            total = per_field_stats[field]["total"]
            f.write(f"  {field:10s}: {acc:5.1f}% ({correct:3d}/{total:3d} correct)\n")
        f.write("\n")

        f.write("PER-DEPARTMENT ACCURACY\n")
        for dept in sorted(per_dept_accuracy.keys()):
            acc = per_dept_accuracy[dept]
            correct = per_dept_stats[dept]["correct"]
            total = per_dept_stats[dept]["total"]
            f.write(f"  {dept:50s}: {acc:5.1f}% ({correct:2d}/{total:2d} entries correct)\n")
        f.write("\n")

        if false_positives:
            f.write("FALSE POSITIVES\n")
            f.write(f"Total: {len(false_positives)}\n\n")
            for fp in false_positives:
                f.write(
                    f"  Entry {fp['entry_num']}: '{fp['text']}' (confidence: {fp['confidence']:.2f})\n"
                )
            f.write("\n")

        f.write("ERROR LIST\n")
        f.write(f"Total entries with errors: {len(all_errors)}\n\n")
        for err in all_errors:
            f.write(f"Entry {err['entry_num']}: {err['department']}\n")
            f.write(f"  Date: {err['date']}, Code: {err['code']}\n")
            f.write(f"  Subject: {err['subject']}\n")
            for fname, fr in err["field_results"].items():
                if not fr["correct"]:
                    alert_marker = " [WEEKDAY ALERT]" if fr.get("alert") else ""
                    f.write(
                        f"    {fname}: extracted='{fr['extracted']}', expected='{fr['expected']}'{alert_marker}\n"
                    )
            f.write("\n")

    print(f"\n   Full report saved to {report_path}")
    print("\n" + "=" * 80)
    print("TEST COMPLETE")
    print("=" * 80)

    return 0


if __name__ == "__main__":
    sys.exit(main())
