#!/usr/bin/env python3
"""
Generate golden fixture test report with per-field accuracy metrics.
This script runs the test and captures all output to a file.
"""

import subprocess
import sys
from pathlib import Path


def main():
    """Run the golden fixture test and capture output."""
    backend_dir = Path(__file__).parent.parent
    fixtures_dir = Path(__file__).parent / "fixtures"
    pdf_path = fixtures_dir / "hubballi_esa_nov2025.pdf"
    csv_path = fixtures_dir / "hubballi_expected.csv"
    results_file = Path(__file__).parent / "hubballi_golden_results.txt"

    # Verify fixtures exist
    if not pdf_path.exists():
        print(f"ERROR: Golden fixture PDF not found: {pdf_path}")
        return 1

    if not csv_path.exists():
        print(f"ERROR: Ground truth CSV not found: {csv_path}")
        return 1

    # Run the test
    print("Running golden fixture test...")
    print(f"  PDF: {pdf_path}")
    print(f"  CSV: {csv_path}")
    print(f"  Results will be saved to: {results_file}")
    print()

    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "tests/test_ocr_v2.py::test_hubballi_golden_fixture",
        "-v",
        "-s",
        "--tb=short",
    ]

    try:
        result = subprocess.run(cmd, cwd=backend_dir, capture_output=True, text=True, timeout=300)

        # Write output to file
        with open(results_file, "w", encoding="utf-8") as f:
            f.write(result.stdout)
            if result.stderr:
                f.write("\n\n=== STDERR ===\n")
                f.write(result.stderr)

        # Print to console
        print(result.stdout)
        if result.stderr:
            print("\n=== STDERR ===", file=sys.stderr)
            print(result.stderr, file=sys.stderr)

        print(f"\n✓ Results saved to: {results_file}")
        return result.returncode

    except subprocess.TimeoutExpired:
        print("ERROR: Test timed out after 300 seconds")
        return 1
    except Exception as e:
        print(f"ERROR: Failed to run test: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
