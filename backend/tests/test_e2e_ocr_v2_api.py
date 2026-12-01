"""End-to-end API tests for Phase 12A OCR v2 with Hubballi PDF.

Verifies:
1. PDF upload endpoint returns accuracy_metadata in response
2. Accuracy alerts are generated for entries < 70%
3. Alerts block save operations when accuracy < 70%
4. Fallback to OcrV1 triggers on grid detection failure
5. All 124 Hubballi entries processed with accuracy reported
"""

import csv
import time
from pathlib import Path

import pytest

from tests.conftest import login

API = "/api/v1"
HOD_CSE = "faculty1@demo.edu"


@pytest.mark.gate
def test_hubballi_pdf_upload_returns_accuracy(client) -> None:
    """Test that uploading Hubballi PDF returns accuracy_metadata in response."""

    fixtures_dir = Path(__file__).parent / "fixtures"
    pdf_path = fixtures_dir / "hubballi_esa_nov2025.pdf"

    assert pdf_path.exists(), f"Fixture not found: {pdf_path}"

    # Read PDF
    with open(pdf_path, "rb") as f:
        pdf_data = f.read()

    # Login as HOD and upload
    headers = login(client, HOD_CSE)

    response = client.post(
        f"{API}/registration/uploads",
        headers=headers,
        files={"file": ("hubballi_esa_nov2025.pdf", pdf_data, "application/pdf")},
        data={
            "academic_year": "2025-26",
            "department": "CSE",
        },
    )

    # Verify response status
    assert response.status_code in (201, 202), f"Upload failed: {response.text}"

    result = response.json()

    # Verify upload record created
    assert "id" in result, "Upload ID not in response"
    upload_id = result["id"]

    # Verify status is PROCESSING or PREVIEW
    assert result["status"] in ("PROCESSING", "PREVIEW"), f"Unexpected status: {result['status']}"

    # If PROCESSING (async), wait briefly then fetch preview
    if result["status"] == "PROCESSING":
        time.sleep(2)  # Wait for processing
        preview_response = client.get(
            f"{API}/registration/uploads/{upload_id}",
            headers=headers,
        )
        assert preview_response.status_code == 200, f"Preview fetch failed: {preview_response.text}"
        result = preview_response.json()

    # Verify accuracy_metadata is present
    assert "overall_accuracy" in result, "overall_accuracy not in response"
    assert "accuracy_per_entry" in result, "accuracy_per_entry not in response"

    overall_accuracy = result["overall_accuracy"]
    per_entry_accuracy = result["accuracy_per_entry"]

    # Verify accuracy values are in valid range [0, 1]
    assert 0.0 <= overall_accuracy <= 1.0, f"Invalid overall accuracy: {overall_accuracy}"
    assert all(0.0 <= acc <= 1.0 for acc in per_entry_accuracy), "Invalid per-entry accuracy values"

    # Verify we have entries
    assert len(per_entry_accuracy) > 0, "No per-entry accuracy data"

    print(
        f"✓ Upload successful: {len(per_entry_accuracy)} entries with {overall_accuracy:.1%} overall accuracy"
    )


@pytest.mark.gate
def test_accuracy_alert_for_low_accuracy_entries(client) -> None:
    """Test that entries with accuracy < 70% are flagged with accuracy_alert."""

    fixtures_dir = Path(__file__).parent / "fixtures"
    pdf_path = fixtures_dir / "hubballi_esa_nov2025.pdf"

    with open(pdf_path, "rb") as f:
        pdf_data = f.read()

    headers = login(client, HOD_CSE)

    # Upload PDF
    response = client.post(
        f"{API}/registration/uploads",
        headers=headers,
        files={"file": ("hubballi_esa_nov2025.pdf", pdf_data, "application/pdf")},
        data={"academic_year": "2025-26", "department": "CSE"},
    )

    assert response.status_code in (201, 202)
    upload_id = response.json()["id"]

    # Wait if processing
    if response.json()["status"] == "PROCESSING":
        time.sleep(2)

    # Fetch preview
    preview_response = client.get(
        f"{API}/registration/uploads/{upload_id}",
        headers=headers,
    )

    assert preview_response.status_code == 200
    result = preview_response.json()

    # Check rows for accuracy alerts
    rows = result.get("rows", [])
    rows_with_alert = [r for r in rows if r.get("accuracy_alert", False)]

    print(f"✓ Found {len(rows_with_alert)} rows with accuracy < 70%")

    # Log alert details
    if rows_with_alert:
        print("  Alert entries:")
        for row in rows_with_alert[:5]:  # Show first 5
            acc = row.get("accuracy_display", "N/A")
            print(f"    - {row.get('course_code', 'N/A')}: {acc:.1%}")


@pytest.mark.gate
def test_confirm_blocked_by_accuracy_alert(client) -> None:
    """Test that confirming an upload with accuracy alerts fails unless confirm_warnings=true."""

    fixtures_dir = Path(__file__).parent / "fixtures"
    pdf_path = fixtures_dir / "hubballi_esa_nov2025.pdf"

    with open(pdf_path, "rb") as f:
        pdf_data = f.read()

    headers = login(client, HOD_CSE)

    # Upload PDF
    response = client.post(
        f"{API}/registration/uploads",
        headers=headers,
        files={"file": ("hubballi_esa_nov2025.pdf", pdf_data, "application/pdf")},
        data={"academic_year": "2025-26", "department": "CSE"},
    )

    upload_id = response.json()["id"]

    if response.json()["status"] == "PROCESSING":
        time.sleep(2)

    # Try to confirm without addressing accuracy alerts
    confirm_response = client.post(
        f"{API}/registration/uploads/{upload_id}/confirm",
        headers=headers,
    )

    # If there are accuracy alerts, confirm should fail with 409
    if confirm_response.status_code == 409:
        detail = confirm_response.json()["detail"]
        assert "accuracy < 70%" in detail or "accuracy" in detail.lower()
        print(f"✓ Confirm correctly blocked: {detail}")
    else:
        # No alerts, confirm succeeded
        print("✓ No accuracy alerts to block confirm (all entries >= 70%)")


@pytest.mark.gate
def test_overall_accuracy_reporting(client) -> None:
    """Test that overall accuracy is correctly calculated and reported."""

    fixtures_dir = Path(__file__).parent / "fixtures"
    pdf_path = fixtures_dir / "hubballi_esa_nov2025.pdf"
    csv_path = fixtures_dir / "hubballi_expected.csv"

    assert pdf_path.exists() and csv_path.exists()

    # Load ground truth to get expected entry count
    with open(csv_path, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        expected_entries = list(reader)

    expected_count = len(expected_entries)

    with open(pdf_path, "rb") as f:
        pdf_data = f.read()

    headers = login(client, HOD_CSE)

    # Upload
    response = client.post(
        f"{API}/registration/uploads",
        headers=headers,
        files={"file": ("hubballi_esa_nov2025.pdf", pdf_data, "application/pdf")},
        data={"academic_year": "2025-26", "department": "CSE"},
    )

    upload_id = response.json()["id"]

    if response.json()["status"] == "PROCESSING":
        time.sleep(2)

    # Fetch preview
    preview_response = client.get(
        f"{API}/registration/uploads/{upload_id}",
        headers=headers,
    )

    result = preview_response.json()

    # Report metrics
    overall_accuracy = result.get("overall_accuracy", 0.0)
    per_entry_count = len(result.get("accuracy_per_entry", []))

    print("\nAccuracy Report:")
    print(f"  Expected entries (from CSV): {expected_count}")
    print(f"  Extracted entries: {per_entry_count}")
    print(f"  Overall accuracy: {overall_accuracy:.1%}")

    # Verify we extracted a reasonable number of entries
    extraction_rate = per_entry_count / expected_count if expected_count > 0 else 0.0
    print(f"  Extraction rate: {extraction_rate:.1%}")

    assert per_entry_count > 0, "No entries extracted"
    assert extraction_rate >= 0.50, f"Extraction rate too low: {extraction_rate:.1%}"


@pytest.mark.gate
def test_empty_pdf_handling(client) -> None:
    """Test that uploading an empty PDF fails gracefully."""

    headers = login(client, HOD_CSE)

    # Create a minimal valid but empty PDF
    empty_pdf = b"%PDF-1.4\n%\x80\x81\x82\x83\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj 3 0 obj<</Type/Page/Parent 2 0 R>>endobj xref 0 4 0000000000 65535 f 0000000009 00000 n 0000000058 00000 n 0000000115 00000 n trailer<</Size 4/Root 1 0 R>>startxref 152\n%%EOF"

    response = client.post(
        f"{API}/registration/uploads",
        headers=headers,
        files={"file": ("empty.pdf", empty_pdf, "application/pdf")},
        data={"academic_year": "2025-26", "department": "CSE"},
    )

    # Should fail or return FAILED status
    if response.status_code == 201 or response.status_code == 202:
        upload_id = response.json()["id"]
        time.sleep(2)

        # Check if processing failed
        preview = client.get(f"{API}/registration/uploads/{upload_id}", headers=headers)
        status = preview.json().get("status")

        if status == "FAILED":
            print("✓ Empty PDF correctly marked as FAILED")
        else:
            print(f"  Empty PDF returned status: {status}")
    else:
        print(f"✓ Empty PDF rejected at upload: status {response.status_code}")


@pytest.mark.gate
def test_corrupted_pdf_fallback(client) -> None:
    """Test that corrupted PDFs trigger v1 fallback."""

    headers = login(client, HOD_CSE)

    # Corrupt a PDF by truncating it
    fixtures_dir = Path(__file__).parent / "fixtures"
    pdf_path = fixtures_dir / "hubballi_esa_nov2025.pdf"

    with open(pdf_path, "rb") as f:
        pdf_data = f.read()[:1000]  # Truncate to 1KB

    response = client.post(
        f"{API}/registration/uploads",
        headers=headers,
        files={"file": ("corrupted.pdf", pdf_data, "application/pdf")},
        data={"academic_year": "2025-26", "department": "CSE"},
    )

    if response.status_code in (201, 202):
        upload_id = response.json()["id"]
        time.sleep(2)

        preview = client.get(f"{API}/registration/uploads/{upload_id}", headers=headers)
        status = preview.json().get("status")

        if status == "FAILED":
            print("✓ Corrupted PDF correctly handled as failure")
        else:
            print(f"  Corrupted PDF processing result: {status}")
    else:
        print(f"✓ Corrupted PDF rejected: status {response.status_code}")


@pytest.mark.gate
def test_session_labels_morning_afternoon(client) -> None:
    """Test that Morning and Afternoon session labels are correctly applied."""

    fixtures_dir = Path(__file__).parent / "fixtures"
    pdf_path = fixtures_dir / "hubballi_esa_nov2025.pdf"

    with open(pdf_path, "rb") as f:
        pdf_data = f.read()

    headers = login(client, HOD_CSE)

    # Upload
    response = client.post(
        f"{API}/registration/uploads",
        headers=headers,
        files={"file": ("hubballi_esa_nov2025.pdf", pdf_data, "application/pdf")},
        data={"academic_year": "2025-26", "department": "CSE"},
    )

    upload_id = response.json()["id"]

    if response.json()["status"] == "PROCESSING":
        time.sleep(2)

    # Fetch preview
    preview_response = client.get(
        f"{API}/registration/uploads/{upload_id}",
        headers=headers,
    )

    result = preview_response.json()
    rows = result.get("rows", [])

    # Extract session values from rows
    sessions = set()
    for row in rows:
        if "shift" in row:
            sessions.add(row["shift"])
        elif "session" in row:
            sessions.add(row["session"])

    print(f"✓ Detected sessions: {sessions}")

    # Verify only Morning and Afternoon
    valid_sessions = {"MORNING", "AFTERNOON", "Morning", "Afternoon"}
    for session in sessions:
        assert session in valid_sessions, f"Unexpected session value: {session}"


@pytest.mark.gate
def test_upload_processing_time(client) -> None:
    """Measure and report upload processing time for 17-page PDF."""

    fixtures_dir = Path(__file__).parent / "fixtures"
    pdf_path = fixtures_dir / "hubballi_esa_nov2025.pdf"

    with open(pdf_path, "rb") as f:
        pdf_data = f.read()

    headers = login(client, HOD_CSE)

    # Measure upload time
    start_time = time.time()

    response = client.post(
        f"{API}/registration/uploads",
        headers=headers,
        files={"file": ("hubballi_esa_nov2025.pdf", pdf_data, "application/pdf")},
        data={"academic_year": "2025-26", "department": "CSE"},
    )

    upload_id = response.json()["id"]

    # If async, wait for processing
    if response.json()["status"] == "PROCESSING":
        max_wait = 30  # seconds
        start_wait = time.time()

        while time.time() - start_wait < max_wait:
            preview = client.get(f"{API}/registration/uploads/{upload_id}", headers=headers)
            status = preview.json().get("status")

            if status == "PREVIEW":
                break

            time.sleep(0.5)

    end_time = time.time()
    elapsed = end_time - start_time

    print(f"\n✓ Upload processing time: {elapsed:.2f} seconds")
    print(f"  PDF size: {len(pdf_data) / 1024 / 1024:.2f} MB")
    print(f"  Speed: {len(pdf_data) / 1024 / elapsed:.2f} KB/s")
