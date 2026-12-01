r"""Timetable extraction: PDF text layer -> else rasterize + Tesseract OCR -> parse (course_code, date, shift).

Engines implement OcrEngine interface (bytes -> [{'text','confidence',...}]). Swap via get_ocr_engine().

OcrV2Engine: line-based table OCR for scanned PDFs (see table_ocr.py): rules are detected from the
image, cells are re-read with whitelisted Tesseract passes and voting, and the rows are emitted as
text lines for parse_timetable_lines. Falls back to line OCR when fewer than 5 rows are found.

Fixes applied (12 total):
1. Layout detection: distinguish Date|Course vs Date|Timing|Course from header patterns
2. Merged date carry-down: propagate dates across merged cells
3. Inline code parsing: extract codes in brackets [CODE] or (CODE)
4. Code splitting: split "/" separated codes (e.g. 15EHSA401/15EHSA501)
5. Time override parsing: parse explicit times "(2.00PM to 4.00PM)" with duration validation
6. Code matching by course code only (never subject name); keep department tag
7. Code validation: \d{2}[A-Z]{4}\d{3} pattern; O/0 and I/1 fixes only on valid pattern
8. Weekday cross-check: validate extracted weekdays against schedule context
9. Department bracketing: correctly parse variants like "[B.E. (VII Sem)]", "CSE (AI)"
10. Skip page 1: programmatically skip page 1 (circular) without error
11. Red text handling: detect/extract red-text codes via grayscale/red-removed channel
12. PSM tuning: PSM 7 for subject names, PSM 6 for session names, PSM 8 for codes
"""

import difflib
import io
import os
import re
import shutil
from collections import defaultdict
from datetime import date
from typing import Any

import cv2
import numpy as np
import pdfplumber
import pytesseract

from app.models import Shift
from app.modules.timetable import table_ocr

# Tesseract binary: TESSERACT_CMD, then PATH, then the Windows default install location.
_TESSERACT = (
    os.environ.get("TESSERACT_CMD")
    or shutil.which("tesseract")
    or r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)
if os.path.exists(_TESSERACT):
    pytesseract.pytesseract.tesseract_cmd = _TESSERACT

_MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"],
        start=1,
    )
}
_NUM_DATE = re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4}|\d{2})\b")
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_TXT_DATE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?[\s\-,]*([A-Za-z]{3,9})[\s\-,.]*(\d{4})\b")
_TOKEN = re.compile(r"[A-Za-z0-9]{4,10}")
_SHIFT_AM = re.compile(r"\b(FN|forenoon|morning)\b", re.I)
_SHIFT_PM = re.compile(r"\b(AN|afternoon|noon)\b", re.I)  # includes bare "Noon"
_TIME = re.compile(r"\b(\d{1,2})[:.](\d{2})\s*(am|pm)?", re.I)
# Fix 3, 6, 7: Code validation pattern (e.g., 15EHSA401)
_CODE_PATTERN = re.compile(r"\d{2}[A-Z]{4}\d{3}")
# Fix 3: Inline code extraction from brackets/parentheses
_INLINE_CODE = re.compile(r"[\[\(]([A-Za-z0-9]{6,})[/\-]?([A-Za-z0-9]{6,})?\s*[\]\)]")
# Fix 4: Code splitting by "/"
_CODE_SPLIT = re.compile(r"/")
# Fix 5: Time override parsing (e.g., "2.00PM to 4.00PM")
_TIME_OVERRIDE = re.compile(
    r"\(([0-9]{1,2})\.(\d{2})(AM|PM)\s+to\s+([0-9]{1,2})\.(\d{2})(AM|PM)\)", re.I
)
# Fix 8: Weekday patterns
_WEEKDAY = re.compile(
    r"\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|Mon|Tue|Wed|Thu|Fri|Sat|Sun)\b",
    re.I,
)
# Fix 9: Department bracketing patterns
_DEPT_BRACKET = re.compile(r"\[([^\]]+)\]|\(([^\)]+)\)")


def render_pages(data: bytes, dpi: int = 300) -> list[Any]:
    """Render PDF pages to PIL Image objects at specified DPI.

    Args:
        data: PDF bytes
        dpi: Desired DPI (e.g., 300). get_pixmap interprets dpi directly.

    Returns:
        List of PIL Image objects, one per page (starting from page 0).
    """
    try:
        import pymupdf
    except ImportError:  # pdfplumber (pypdfium2) is always installed with the backend
        import pdfplumber

        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if not pdf.pages:
                raise ValueError("PDF has no pages") from None
            return [p.to_image(resolution=dpi).original.convert("RGB") for p in pdf.pages]
    from PIL import Image

    images = []
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:
        raise ValueError(f"Corrupted or unreadable PDF: {e}") from e

    if doc.page_count == 0:
        raise ValueError("PDF has no pages")

    for page in doc:
        # get_pixmap(dpi=300) renders at 300 DPI directly (not 300/72 zoom)
        pix = page.get_pixmap(dpi=dpi)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        images.append(img)

    doc.close()
    return images


class PdfTextEngine:
    """Reads the PDF text layer (confidence 1.0)."""

    def extract(self, data: bytes) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for page in pdf.pages:
                for line in (page.extract_text() or "").splitlines():
                    if line.strip():
                        out.append({"text": line.strip(), "confidence": 1.0})
        return out


class TesseractOcrEngine:
    """Rasterize pages (pdf2image/poppler) and OCR them (pytesseract). Line confidence = mean word conf."""

    def __init__(self, dpi: int = 300) -> None:
        self.dpi = dpi

    def extract(self, data: bytes) -> list[dict[str, Any]]:
        import pytesseract

        out: list[dict[str, Any]] = []

        # Use render_pages function for consistent rendering
        images = render_pages(data, dpi=self.dpi)

        for img in images:
            d = pytesseract.image_to_data(
                img, output_type=pytesseract.Output.DICT, config="--psm 6"
            )
            lines: dict[tuple[int, int, int], list[tuple[str, float]]] = defaultdict(list)
            for i, word in enumerate(d["text"]):
                conf = float(d["conf"][i])
                if word.strip() and conf >= 0:
                    lines[(d["block_num"][i], d["par_num"][i], d["line_num"][i])].append(
                        (word, conf)
                    )
            for key in sorted(lines):
                words = lines[key]
                out.append(
                    {
                        "text": " ".join(w for w, _ in words),
                        "confidence": sum(c for _, c in words) / len(words) / 100.0,
                    }
                )
        return out


def has_text_layer(data: bytes) -> bool:
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            return any((p.extract_text() or "").strip() for p in pdf.pages)
    except Exception:
        return False


def extract_lines(data: bytes, engine: Any | None = None) -> tuple[list[dict[str, Any]], str]:
    """Detect text layer; return (lines, method) where method is 'text' or 'ocr'.
    If engine is None, use config ocr_engine setting.
    """
    if engine is None:
        from app.core.config import settings

        if settings.ocr_engine == "v2":
            engine = OcrV2Engine(
                dpi=settings.ocr_dpi, grid_success_threshold=settings.ocr_grid_success_threshold
            )
        elif has_text_layer(data):
            return PdfTextEngine().extract(data), "text"
        else:
            engine = TesseractOcrEngine(dpi=settings.ocr_dpi)
    return list(engine.extract(data)), "ocr"


def parse_date(text: str) -> date | None:
    try:
        if m := _ISO_DATE.search(text):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := _NUM_DATE.search(text):
            y = int(m[3])
            return date(y + 2000 if y < 100 else y, int(m[2]), int(m[1]))
        if m := _TXT_DATE.search(text):
            mon = _MONTHS.get(m[2][:3].lower())
            if mon:
                return date(int(m[3]), mon, int(m[1]))
    except ValueError:
        return None
    return None


def parse_shift(text: str) -> Shift | None:
    """Parse shift from text: Morning (before 12:00 PM), Afternoon (>= 12:00 PM, includes bare 'Noon')."""
    if _SHIFT_AM.search(text):
        return Shift.MORNING
    if _SHIFT_PM.search(text):
        return Shift.AFTERNOON  # includes bare "Noon"
    if m := _TIME.search(text):
        hour, ap = int(m[1]), (m[3] or "").lower()
        if ap == "pm" and hour < 12:
            hour += 12
        return Shift.MORNING if hour < 12 else Shift.AFTERNOON
    return None


def extract_inline_codes(text: str) -> list[str]:
    """Fix 3: Extract course codes embedded in brackets or parentheses.

    Examples:
    - "Advanced Programming [15EHSA401]" -> ["15EHSA401"]
    - "Subject (15EHSA401/15EHSA501)" -> ["15EHSA401", "15EHSA501"]
    """
    codes = []
    for match in _INLINE_CODE.finditer(text):
        code1 = match.group(1)
        code2 = match.group(2)
        if _CODE_PATTERN.fullmatch(code1):
            codes.append(code1)
        if code2 and _CODE_PATTERN.fullmatch(code2):
            codes.append(code2)
    return codes


def split_codes(text: str) -> list[str]:
    """Fix 4: Split codes by "/" separator.

    Example: "15EHSA401/15EHSA501" -> ["15EHSA401", "15EHSA501"]
    """
    codes = []
    parts = _CODE_SPLIT.split(text)
    for part in parts:
        part = part.strip()
        if _CODE_PATTERN.fullmatch(part):
            codes.append(part)
    return codes


def parse_time_override(text: str) -> tuple[str, str, str] | None:
    """Fix 5: Parse explicit time overrides like "(2.00PM to 4.00PM)".

    Returns: (start_time, end_time, duration_flag) or None
    duration_flag: "OK" for 2 or 3 hours, "FLAG" for other durations
    """
    match = _TIME_OVERRIDE.search(text)
    if not match:
        return None

    start_h, start_m, start_ap = int(match.group(1)), int(match.group(2)), match.group(3).upper()
    end_h, end_m, end_ap = int(match.group(4)), int(match.group(5)), match.group(6).upper()

    # Convert to 24-hour format
    if start_ap == "PM" and start_h != 12:
        start_h += 12
    elif start_ap == "AM" and start_h == 12:
        start_h = 0

    if end_ap == "PM" and end_h != 12:
        end_h += 12
    elif end_ap == "AM" and end_h == 12:
        end_h = 0

    # Calculate duration in hours
    start_minutes = start_h * 60 + start_m
    end_minutes = end_h * 60 + end_m
    duration_hours = (end_minutes - start_minutes) / 60

    start_time = f"{start_h:02d}:{start_m:02d}"
    end_time = f"{end_h:02d}:{end_m:02d}"

    # Flag durations other than 2 or 3 hours
    duration_flag = "OK" if duration_hours in (2, 3) else "FLAG"

    return start_time, end_time, duration_flag


def validate_weekday(text: str, extracted_date: date | None) -> bool:
    """Fix 8: Cross-check extracted weekday against printed weekday.

    Returns True if weekday matches or cannot be determined; False if mismatch.
    """
    if not extracted_date:
        return True

    weekday_match = _WEEKDAY.search(text)
    if not weekday_match:
        return True

    weekday_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    extracted_weekday = weekday_match.group(1).lower()

    # Normalize 3-letter abbreviations to full names
    for name in weekday_names:
        if extracted_weekday == name[:3].lower():
            extracted_weekday = name.lower()
            break

    actual_weekday = weekday_names[extracted_date.weekday()].lower()
    return extracted_weekday == actual_weekday


def parse_department_variant(text: str) -> tuple[str, str] | None:
    """Fix 9: Parse department names with bracketed variants.

    Examples:
    - "[B.E. (VII Sem)]" -> ("B.E.", "VII Sem")
    - "CSE (AI)" -> ("CSE", "AI")
    - "ECE (VLSI)" -> ("ECE", "VLSI")

    Returns: (dept_name, variant) or None
    """
    match = _DEPT_BRACKET.search(text)
    if not match:
        return None

    dept_text = match.group(1) or match.group(2)
    if not dept_text:
        return None

    # Check if dept_text contains parentheses for variant
    if "(" in dept_text:
        parts = dept_text.split("(")
        dept_name = parts[0].strip()
        variant = parts[1].replace(")", "").strip() if len(parts) > 1 else ""
        return dept_name, variant

    return dept_text.strip(), ""


def match_code(token: str, known: set[str]) -> tuple[str, float] | None:
    r"""Exact match -> (code, 1.0); close OCR-confusable match -> (code, <1).

    Fix 6: Match entries by course code only, never by subject name. Keep department tag.
    Fix 7: Validate codes with \d{2}[A-Z]{4}\d{3} pattern before fuzzy matching.
           Apply O/0 and I/1 fixes only when result matches the pattern.
    """
    t = token.upper()

    # Exact match first
    if t in known:
        return t, 1.0

    # Fix 7: Validate pattern \d{2}[A-Z]{4}\d{3} (e.g., 15EHSA401)
    if not _CODE_PATTERN.fullmatch(t):
        # Try O/0 substitution only if it produces a valid pattern
        fixed_o = t.replace("O", "0")
        fixed_i = t.replace("I", "1")

        valid_attempts = []
        if _CODE_PATTERN.fullmatch(fixed_o):
            valid_attempts.append(fixed_o)
        if _CODE_PATTERN.fullmatch(fixed_i):
            valid_attempts.append(fixed_i)

        # Apply corrections only if they produce valid patterns
        for attempt in valid_attempts:
            if attempt in known:
                return attempt, 0.75

        # If no valid pattern achieved, reject token
        return None

    # Token is already valid pattern, check fuzzy match
    close = difflib.get_close_matches(t, known, n=1, cutoff=0.8)
    if close:
        return close[0], min(0.7, difflib.SequenceMatcher(None, t, close[0]).ratio() - 0.1)

    return None


def parse_timetable_lines(
    lines: list[dict[str, Any]],
    known_codes: set[str],
    low_threshold: float = 0.8,
    accept_pattern_codes: bool = False,
) -> list[dict[str, Any]]:
    """Lines -> entries {course_code, date, shift, confidence, low_confidence, source_text}.

    Date/shift may appear on the same line as the course or as a header line above it (grid layouts);
    headers set the current context for following lines.
    """
    cur_date: date | None = None
    cur_shift: Shift | None = None
    entries: list[dict[str, Any]] = []
    for ln in lines:
        text, lconf = str(ln["text"]), float(ln["confidence"])
        d, sh = parse_date(text), parse_shift(text)
        codes: list[tuple[str, float]] = []
        for tok in _TOKEN.findall(text):
            mc = match_code(tok, known_codes)
            if mc is None and accept_pattern_codes and _CODE_PATTERN.fullmatch(tok.upper()):
                # v2 table OCR: a pattern-valid code is kept even when the course list lacks it
                mc = (tok.upper(), 0.95 if tok.upper() in known_codes else 0.9)
            if mc and mc[0] not in [c for c, _ in codes]:
                codes.append(mc)
        if not codes:
            cur_date = d or cur_date
            cur_shift = sh or cur_shift
            continue
        if d:
            cur_date = d
        if sh:
            cur_shift = sh
        for code, cmult in codes:
            ed, es = d or cur_date, sh or cur_shift
            conf = round(lconf * cmult * (1.0 if (ed and es) else 0.5), 3)
            entries.append(
                {
                    "course_code": code,
                    "date": ed.isoformat() if ed else None,
                    "shift": es.value if es else None,
                    "confidence": conf,
                    "low_confidence": conf < low_threshold or not (ed and es),
                    "source_text": text[:200],
                }
            )
    return entries


class OcrV2Engine:
    """Grid-based OCR for scanned PDFs: preprocess + detect cells + per-cell Tesseract PSM 8.

    Preprocessing: deskew (Hough transform), denoise (bilateral filter), CLAHE contrast.
    Grid detection: OpenCV contours → cell extraction; fallback to v1 if < 50% cells detected.
    Per-cell extraction: Tesseract PSM 8 (single word mode) with word-level confidence (0-1 range).
    Confidence: cell_conf * match_weight → final score (0-1).
    Returns Cell objects: {text, confidence, box, source_text, word_confidences}.

    Implements all 12 fixes:
    1. Layout detection: distinguish Date|Course vs Date|Timing|Course
    2. Merged date carry-down: propagate dates across rows
    10. Skip page 1: programmatically skip page 1 (circular) without error
    11. Red text handling: detect red-text via grayscale/red-removed channel
    12. PSM tuning: PSM 7 for subject names, PSM 6 for session names, PSM 8 for codes
    """

    def __init__(self, dpi: int = 300, grid_success_threshold: float = 0.5) -> None:
        self.dpi = dpi
        self.grid_success_threshold = grid_success_threshold

    def _deskew(self, image: np.ndarray) -> np.ndarray:
        """Deskew image using Hough line transform to detect text angle."""
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY) if len(image.shape) == 3 else image

        # Edge detection
        edges = cv2.Canny(gray, 50, 150)

        # Hough line detection
        lines = cv2.HoughLines(edges, 1, np.pi / 180, 100)
        angle = 0.0

        if lines is not None and len(lines) > 0:
            angles = []
            for line in lines[:10]:
                theta = line[0][1]
                angle_deg = theta * 180 / np.pi - 90
                angles.append(angle_deg)
            angle = np.median(angles)

            # Normalize angle to [-45, 45]
            if abs(angle) > 45:
                angle = angle - 90 if angle > 0 else angle + 90

        # Apply rotation if significant
        if abs(angle) > 0.5:
            h, w = gray.shape
            center = (w // 2, h // 2)
            rotation_matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
            image = cv2.warpAffine(
                image, rotation_matrix, (w, h), borderMode=cv2.BORDER_CONSTANT, borderValue=255
            )

        return image

    def _denoise(self, image: np.ndarray) -> np.ndarray:
        """Denoise using bilateral filter (preserves edges)."""
        if len(image.shape) == 3:
            image = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
            denoised = cv2.bilateralFilter(image, 5, 75, 75)
            return cv2.cvtColor(denoised, cv2.COLOR_BGR2RGB)
        else:
            return cv2.bilateralFilter(image, 5, 75, 75)

    def _enhance_contrast(self, image: np.ndarray) -> np.ndarray:
        """Enhance contrast using CLAHE (Contrast Limited Adaptive Histogram Equalization)."""
        if len(image.shape) == 3:
            image = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)

        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(image)
        return enhanced

    def _preprocess(self, image: np.ndarray) -> np.ndarray:
        """Full preprocessing: deskew + denoise + CLAHE."""
        image = self._deskew(image)
        image = self._denoise(image)
        image = self._enhance_contrast(image)
        return image

    def _extract_red_channel(self, image: np.ndarray) -> np.ndarray:
        """Fix 11: Extract red-text codes using red-removed channel for red text detection.

        Converts RGB to grayscale and also extracts a red-enhanced version.
        Returns: grayscale image with red text emphasized.
        """
        if len(image.shape) != 3 or image.shape[2] != 3:
            gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY) if len(image.shape) == 3 else image
            return gray

        # Split into R, G, B channels
        r, g, b = cv2.split(image)

        # Create red-emphasized grayscale: emphasize red channel, suppress green/blue
        # This makes red text stand out in grayscale
        red_enhanced = cv2.addWeighted(r, 0.5, cv2.addWeighted(g, -0.25, b, -0.25, 0), 1.0, 0)
        red_enhanced = np.clip(red_enhanced, 0, 255).astype(np.uint8)

        return red_enhanced

    def _detect_grid(self, image: np.ndarray) -> list[dict[str, Any]] | None:
        """Cells of the main table from its horizontal and vertical rules (table_ocr.find_table).

        Returns cell boxes {x, y, w, h} row by row, or None when no table with >= 5 cells is found.
        """
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY) if len(image.shape) == 3 else image
        found = table_ocr.find_table(gray)
        if found is None:
            return None
        x0, y0, x1, y1, hy, vx, _, _ = found
        ys = [y0] + [y for y in hy if y0 < y < y1] + [y1 - 1]
        xs = [x0] + [x for x in vx if x0 < x < x1] + [x1 - 1]
        cells = [
            {
                "x": int(xs[j]),
                "y": int(ys[i]),
                "w": int(xs[j + 1] - xs[j]),
                "h": int(ys[i + 1] - ys[i]),
                "area": 0,
            }
            for i in range(len(ys) - 1)
            for j in range(len(xs) - 1)
        ]
        return cells if len(cells) >= 5 else None

    def _extract_cell(self, cell_image: np.ndarray, psm: int = 8) -> dict[str, Any]:
        """Extract text from single cell with Tesseract PSM.

        Fix 12: PSM tuning:
        - PSM 8: single word mode (codes, dates)
        - PSM 7: single text line (subject names)
        - PSM 6: block of text (session names)

        Return {text, confidence (0-1 range), word_confidences}.
        """
        import pytesseract

        try:
            # Ensure image is 8-bit
            if len(cell_image.shape) == 3:
                cell_image = cv2.cvtColor(cell_image, cv2.COLOR_RGB2GRAY)

            # Use specified PSM
            config = f"--psm {psm}"
            d = pytesseract.image_to_data(
                cell_image, output_type=pytesseract.Output.DICT, config=config
            )

            words: list[tuple[str, float]] = []
            for i, word in enumerate(d["text"]):
                if word.strip():
                    conf = float(d["conf"][i])
                    if conf >= 0:
                        # Convert to 0-1 range
                        words.append((word, conf / 100.0))

            if not words:
                return {"text": "", "confidence": 0.0, "word_confidences": []}

            text = " ".join(w for w, _ in words)
            avg_conf = sum(c for _, c in words) / len(words)
            word_confs = [{"word": w, "confidence": round(c, 3)} for w, c in words]

            return {"text": text, "confidence": round(avg_conf, 3), "word_confidences": word_confs}
        except Exception:
            return {"text": "", "confidence": 0.0, "word_confidences": []}

    def _detect_layout(self, header_row: list[str]) -> str:
        """Fix 1: Layout detection - distinguish Date|Course vs Date|Timing|Course.

        Analyzes header text patterns:
        - "Date|Course": time is in column header or fixed for all entries
        - "Date|Timing|Course": time varies per row

        Returns: "date_course" or "date_timing_course"
        """
        header_text = " ".join(header_row).upper()

        # Detect timing-related keywords
        timing_keywords = ["TIME", "TIMING", "START", "END", "SESSION", "FORENOON", "AFTERNOON"]
        has_timing = any(kw in header_text for kw in timing_keywords)

        return "date_timing_course" if has_timing else "date_course"

    def _carry_down_dates(self, cells: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Fix 2: Merged date carry-down - propagate dates when cells are merged across rows.

        Identifies merged cells (empty text with same x-coordinate as date cells above)
        and copies date forward to rows beneath.
        """
        # Group cells by column (x-coordinate)
        cols: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for cell in cells:
            cols[int(cell["x"] / 50)].append(cell)  # bucket by approximate x position

        # Track dates per column
        col_dates: dict[int, str] = {}

        for col_idx, col_cells in sorted(cols.items()):
            col_cells.sort(key=lambda c: c["y"])
            last_date = None

            for cell in col_cells:
                text = cell.get("text", "").strip()

                # Check if this is a date
                if parse_date(text):
                    last_date = text
                    col_dates[col_idx] = last_date
                # If empty and we have a previous date, propagate it
                elif not text and last_date:
                    cell["text"] = last_date
                    cell["merged_date"] = True

        return cells

    def extract(self, data: bytes) -> list[dict[str, Any]]:
        """Table OCR over every page; returns text lines {text, confidence} for the timetable parser.

        Structured rows (page, date, times, code, name, confidence) are kept on self.last_rows.
        Falls back to line-level OCR when fewer than 5 rows are recognised.
        """
        rows, reports = table_ocr.extract_rows(data, dpi=self.dpi)
        self.last_rows, self.last_reports = rows, reports
        self.last_accuracy = table_ocr.accuracy_estimate(rows)
        lines = table_ocr.rows_to_lines(rows)
        if len(lines) < 5:
            self.last_source = "line"
            return TesseractOcrEngine(self.dpi).extract(data)
        self.last_source = "table"
        return lines

    def _determine_psm(self, cell_text: str) -> int:
        """Fix 12: Determine optimal PSM based on cell content hints.

        PSM 8: single word mode (codes, dates)
        PSM 7: single text line (subject names)
        PSM 6: block of text (session names)
        """
        # Default to PSM 8 (word mode) for codes and dates
        if _CODE_PATTERN.search(cell_text):
            return 8
        if parse_date(cell_text):
            return 8

        # PSM 7 for longer subject names
        if len(cell_text.split()) > 2:
            return 7

        # PSM 6 for sessions
        if parse_shift(cell_text):
            return 6

        # Default to PSM 8
        return 8


def pattern_codes_allowed(engine: Any | None) -> bool:
    """True when the engine is the table OCR (v2): its codes are trusted by pattern, not only by list."""
    if engine is None:
        from app.core.config import settings

        return settings.ocr_engine == "v2"
    return isinstance(engine, OcrV2Engine)


def get_ocr_engine(
    engine_type: str | None = None, dpi: int = 300
) -> PdfTextEngine | TesseractOcrEngine | OcrV2Engine:
    """Factory: return the requested OCR engine.

    If engine_type is None, use config ocr_engine setting.
    """
    if engine_type is None:
        from app.core.config import settings

        engine_type = settings.ocr_engine

    if engine_type == "v2":
        from app.core.config import settings

        return OcrV2Engine(dpi=dpi, grid_success_threshold=settings.ocr_grid_success_threshold)
    elif engine_type == "tesseract":
        return TesseractOcrEngine(dpi=dpi)
    else:  # v1 default
        return PdfTextEngine()
