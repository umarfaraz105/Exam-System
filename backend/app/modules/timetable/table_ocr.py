"""Line-based table OCR for scanned ESA timetables (Hubballi format).

Pipeline per page:
1. Render at 300 DPI (pymupdf if installed, else pdfplumber/pypdfium2) and deskew with Hough lines.
2. Find the bordered table: long horizontal and vertical rules (morphology), largest component.
3. Row boundaries = horizontal rules; column boundaries = vertical rules. A rule missing in one
   column (e.g. a date spanning two course rows) merges those cells.
4. Erase the rules from the image, then OCR each cell:
   - course code: every text line is re-read with an alphanumeric whitelist at several scales and
     segmentation modes; a code counts only if it matches \\d{2}[A-Z]{4}\\d{3} after position-aware
     repair, and needs enough votes (CODE_MIN_VOTES out of CODE_VARIANTS).
   - date: digit/slash whitelist, voted the same way; candidates are scored against the printed
     weekday and the document's dominant month.
   - times: explicit ranges like "2.00PM to 5.00PM" (timing column, else the header default).
5. Document-level consistency: a subject name read with a one-character-different code is
   corrected to the code that the same subject name carries most often.

Returns structured rows; `rows_to_lines` converts them to text lines for the timetable parser.
No dependency on the app package so it can be unit-tested on its own.
"""

from __future__ import annotations

import datetime as dt
import difflib
import os
import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import cv2
import numpy as np
import pytesseract

# Each Tesseract call is its own process, so one thread per call is enough. Parallel calls then
# use the cores instead of competing for them. Results are collected in input order, so votes match a serial run.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")
OCR_WORKERS = int(os.environ.get("OCR_WORKERS") or min(8, os.cpu_count() or 2))
_POOL = ThreadPoolExecutor(max_workers=OCR_WORKERS, thread_name_prefix="tesseract")
# Word positions of one crop, read once and shared by the layout scan and the text read (main thread only).
_WORD_CACHE: dict[tuple[tuple[int, ...], bytes], dict[str, Any]] = {}
# Crop readers memoised by crop content: one date or time cell serves several course rows.
_MEMO: dict[tuple[Any, ...], Any] = {}


def _memo_crop(fn: Any) -> Any:
    def wrapper(crop: np.ndarray, *args: Any) -> Any:
        key = (fn.__name__, crop.shape, crop.tobytes(), args)
        if key not in _MEMO:
            _MEMO[key] = fn(crop, *args)
        return _MEMO[key]

    return wrapper


def _word_data(crop: np.ndarray) -> dict[str, Any]:
    key = (crop.shape, crop.tobytes())
    d = _WORD_CACHE.get(key)
    if d is None:
        d = pytesseract.image_to_data(
            _pad_otsu(crop), output_type=pytesseract.Output.DICT, config="--psm 6"
        )
        _WORD_CACHE[key] = d
    return d


CODE_RE = re.compile(r"\d{2}[A-Z]{4}\d{3}")
DIGIT_FIX = {
    "O": "0",
    "Q": "0",
    "D": "0",
    "I": "1",
    "L": "1",
    "|": "1",
    "S": "5",
    "B": "8",
    "Z": "2",
    "G": "6",
    "T": "1",
    "A": "4",
    "J": "1",
}
LETTER_FIX = {"0": "O", "1": "I", "5": "S", "8": "B", "2": "Z", "6": "G", "4": "A", "Q": "O"}
DATE_RE = re.compile(r"(\d{1,2})\s*[/\-.,]\s*(\d{1,2})\s*[/\-.,]\s*(\d{4})")
TIME_OVR = re.compile(
    r"\(?\s*(\d{1,2})\s*[.:]\s*(\d{2})\s*([AP]M)\s*(?:to|TO|To|-|–)\s*(\d{1,2})\s*[.:]\s*(\d{2})\s*([AP]M)\s*\)?",
    re.I,
)
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8}

ALNUM = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789()/&-"
DIGSLASH = "0123456789/-."
TIME_WL = "0123456789.:AMPMtoTO() "

# (scale, psm) pairs voted for names, dates and times; code variants add PSM 8 and adaptive binarisation.
VARIANTS = [(1.0, 7), (1.5, 7), (1.5, 6), (2.0, 7), (3.0, 7), (3.0, 13)]
CODE_VARIANTS = [(s, p, False) for s, p in VARIANTS] + [
    (1.5, 8, False),
    (2.0, 8, False),
    (1.5, 7, True),
    (2.0, 7, True),
    (3.0, 7, True),
]
CODE_MIN_VOTES = 3
CONF_FULL_VOTES = 8  # code votes at which confidence reaches 1.0
DEFAULT_TIMES = ("14:00", "17:00")


# ---------------------------------------------------------------- text helpers


def fix_code(tok: str) -> str | None:
    """Position-aware repair of a 9-character course code (dd AAAA ddd)."""
    t = tok.upper()
    if len(t) != 9:
        return None
    out = []
    for i, ch in enumerate(t):
        if i in (0, 1, 6, 7, 8):
            out.append(DIGIT_FIX.get(ch, ch))
        else:
            out.append(LETTER_FIX.get(ch, ch))
    s = "".join(out)
    return s if CODE_RE.fullmatch(s) else None


def parse_date_text(text: str) -> dt.date | None:
    m = DATE_RE.search(text.replace("O", "0").replace("o", "0"))
    if not m:
        return None
    try:
        return dt.date(int(m[3]), int(m[2]), int(m[1]))
    except ValueError:
        return None


def parse_time_override(text: str) -> tuple[str, str] | None:
    m = TIME_OVR.search(text)
    if not m:
        return None

    def to24(h: str, mi: str, ap: str) -> str:
        return f"{int(h) % 12 + (12 if ap.upper() == 'PM' else 0):02d}:{int(mi):02d}"

    return to24(m[1], m[2], m[3]), to24(m[4], m[5], m[6])


def semester_from(text: str) -> int | None:
    t = text.upper().replace("1", "I").replace("L", "I")
    m = re.search(r"\b(VIII|VII|VI|IV|V|III|II|I)\s*[^A-Z0-9]{0,3}\s*SEM", t)
    return ROMAN[m[1]] if m else None


def weekday_from(text: str) -> str | None:
    for tok in re.findall(r"[A-Za-z]{5,10}", text):
        m = difflib.get_close_matches(tok.capitalize(), WEEKDAYS, n=1, cutoff=0.7)
        if m:
            return str(m[0])
    return None


def clean_name(text: str, codes: list[str]) -> str:
    t = TIME_OVR.sub(" ", text)
    for c in codes:
        t = t.replace(c, " ")
    keep = []
    for tok in t.split():
        digits = sum(ch.isdigit() for ch in tok)
        if digits >= 3 or (digits >= 1 and tok.isupper() and len(tok) >= 6):
            continue  # garbled course-code fragment
        keep.append(tok)
    t = " ".join(keep)
    t = re.sub(r"[()\[\]_=|~\-—–:]+", " ", t)
    return re.sub(r"\s+", " ", t).strip(" .,;")


def to_12h(hhmm: str) -> str:
    h, m = int(hhmm[:2]), int(hhmm[3:5])
    return f"{h % 12 or 12}.{m:02d}{'PM' if h >= 12 else 'AM'}"


# ---------------------------------------------------------------- rendering and geometry


def render_gray(data: bytes, page_index: int, dpi: int = 300) -> np.ndarray:
    """Grayscale render of one page. pymupdf if installed, else pdfplumber (pypdfium2)."""
    try:
        import pymupdf

        doc = pymupdf.open(stream=data, filetype="pdf")
        try:
            pix = doc[page_index].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
            return np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w).copy()
        finally:
            doc.close()
    except ImportError:
        import io

        import pdfplumber

        with pdfplumber.open(io.BytesIO(data)) as pdf:
            pil = pdf.pages[page_index].to_image(resolution=dpi).original.convert("L")
            return np.array(pil)


def line_masks(gray: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    h, w = gray.shape
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 41, 12)
    hl = cv2.morphologyEx(
        bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, w // 30), 1))
    )
    vl = cv2.morphologyEx(
        bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(40, h // 30)))
    )
    return bw, hl, vl


def deskew(gray: np.ndarray) -> np.ndarray:
    _, hl, _ = line_masks(gray)
    lines = cv2.HoughLinesP(
        hl, 1, np.pi / 1800, 200, minLineLength=gray.shape[1] // 5, maxLineGap=20
    )
    if lines is None:
        return gray
    angs = []
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        a = float(np.degrees(np.arctan2(y2 - y1, x2 - x1)))
        if abs(a) < 10:
            angs.append(a)
    if not angs:
        return gray
    ang = float(np.median(angs))
    if abs(ang) < 0.05:
        return gray
    h, w = gray.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), ang, 1.0)
    return cv2.warpAffine(
        gray, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=255
    )


def _cluster(pos: list[int], gap: int = 12) -> list[int]:
    if not pos:
        return []
    groups, cur = [], [pos[0]]
    for p in pos[1:]:
        if p - cur[-1] <= gap:
            cur.append(p)
        else:
            groups.append(cur)
            cur = [p]
    groups.append(cur)
    return [int(round(np.mean(g))) for g in groups]


def find_table(
    gray: np.ndarray,
) -> tuple[int, int, int, int, list[int], list[int], np.ndarray, np.ndarray] | None:
    """Bounding box, horizontal rule ys, vertical rule xs, and the line masks of the main table."""
    _, hl, vl = line_masks(gray)
    comb = cv2.bitwise_or(hl, vl)
    cnts, _ = cv2.findContours(comb, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    x, y, w, h = cv2.boundingRect(max(cnts, key=cv2.contourArea))
    rows = hl[y : y + h, x : x + w].sum(axis=1) / 255.0
    cols = vl[y : y + h, x : x + w].sum(axis=0) / 255.0
    hy = [y + p for p in _cluster([i for i, v in enumerate(rows) if v > 0.25 * w])]
    vx = [x + p for p in _cluster([i for i, v in enumerate(cols) if v > 0.5 * h])]
    return x, y, x + w, y + h, hy, vx, hl, vl


def erase_rules(g: np.ndarray, hl: np.ndarray, vl: np.ndarray) -> np.ndarray:
    rules = cv2.dilate(
        cv2.bitwise_or(hl, vl), cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)), iterations=2
    )
    out = g.copy()
    out[rules > 0] = 255
    return out


def boundary_present(hl: np.ndarray, y: int, xa: int, xb: int) -> bool:
    lo, hi = max(0, y - 5), min(hl.shape[0], y + 6)
    band = hl[lo:hi, xa + 15 : xb - 15]
    if band.size == 0:
        return True
    return bool((band.max(axis=0) > 0).mean() > 0.6)


def _merged_spans(hl: np.ndarray, hy: list[int], xa: int, xb: int) -> list[tuple[int, int]]:
    """Row-band spans for one column. Band b (1-based) lies between hy[b-1] and hy[b]."""
    nb = len(hy)
    spans, start = [], 1
    for k in range(2, nb):
        if boundary_present(hl, hy[k - 1], xa, xb):
            spans.append((start, k - 1))
            start = k
    spans.append((start, nb - 1))
    return spans


# ---------------------------------------------------------------- OCR primitives


def _pad_otsu(img: np.ndarray) -> np.ndarray:
    _, th = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return cv2.copyMakeBorder(th, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)


def ocr_lines(crop: np.ndarray) -> list[tuple[str, float]]:
    """Free-text OCR (psm 6) grouped into lines, with mean word confidence in 0..1."""
    d = _word_data(crop)
    lines: dict[tuple[int, int, int], list[tuple[str, float]]] = defaultdict(list)
    for i, word in enumerate(d["text"]):
        conf = float(d["conf"][i])
        if word.strip() and conf >= 0:
            lines[(d["block_num"][i], d["par_num"][i], d["line_num"][i])].append((word, conf))
    out = []
    for k in sorted(lines):
        ws = lines[k]
        out.append((" ".join(w for w, _ in ws), sum(c for _, c in ws) / len(ws) / 100.0))
    return out


def line_boxes(crop: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Bounding boxes (x0, y0, x1, y1) of text lines in a cell crop."""
    d = _word_data(crop)
    boxes: dict[tuple[int, int, int], list[tuple[int, int, int, int]]] = defaultdict(list)
    for i, word in enumerate(d["text"]):
        if word.strip() and float(d["conf"][i]) >= 0:
            boxes[(d["block_num"][i], d["par_num"][i], d["line_num"][i])].append(
                (d["left"][i], d["top"][i], d["width"][i], d["height"][i])
            )
    out = []
    for k in sorted(boxes):
        bs = boxes[k]
        x0 = min(b[0] for b in bs) - 20
        y0 = min(b[1] for b in bs) - 20
        x1 = max(b[0] + b[2] for b in bs) - 20
        y1 = max(b[1] + b[3] for b in bs) - 20
        out.append((max(0, x0), max(0, y0), x1, y1))
    return out


def _ocr_variant(
    sub: np.ndarray, whitelist: str | None, scale: float, psm: int, adaptive: bool = False
) -> str:
    img = cv2.resize(sub, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    if adaptive:
        th = cv2.adaptiveThreshold(
            img, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 51, 15
        )
        th = cv2.copyMakeBorder(th, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
    else:
        th = _pad_otsu(img)
    cfg = f"--psm {psm}" + (f" -c tessedit_char_whitelist={whitelist}" if whitelist else "")
    return str(pytesseract.image_to_string(th, config=cfg)).strip()


def _line_subcrops(crop: np.ndarray) -> Iterator[np.ndarray]:
    for x0, y0, x1, y1 in line_boxes(crop):
        if y1 - y0 < 6:
            continue
        yield crop[
            max(0, y0 - 6) : min(crop.shape[0], y1 + 6), max(0, x0 - 6) : min(crop.shape[1], x1 + 6)
        ]


def _code_reads(sub: np.ndarray, scale: float, psm: int, ad: bool) -> set[str]:
    seen = set()
    for part in re.split(r"[\s()/]+", _ocr_variant(sub, ALNUM, scale, psm, ad)):
        if len(part) == 9 and (c := fix_code(part)):
            seen.add(c)
    return seen


@_memo_crop
def vote_codes(crop: np.ndarray) -> list[tuple[str, int]]:
    """Course codes in a cell with the number of OCR variants that read each one."""
    votes: dict[str, int] = defaultdict(int)
    tasks = [
        (sub, scale, psm, ad) for sub in _line_subcrops(crop) for scale, psm, ad in CODE_VARIANTS
    ]
    for seen in _POOL.map(lambda t: _code_reads(*t), tasks):
        for c in seen:
            votes[c] += 1
    return sorted(votes.items(), key=lambda kv: -kv[1])


def _date_read(sub: np.ndarray, scale: float, psm: int) -> dt.date | None:
    return parse_date_text(_ocr_variant(sub, DIGSLASH, scale, psm))


@_memo_crop
def vote_date_cands(crop: np.ndarray) -> dict[dt.date, int]:
    votes: dict[dt.date, int] = defaultdict(int)
    tasks = [(sub, scale, psm) for sub in _line_subcrops(crop) for scale, psm in VARIANTS]
    for d in _POOL.map(lambda t: _date_read(*t), tasks):
        if d:
            votes[d] += 1
    return dict(votes)


def _duration_h(t: tuple[str, str]) -> float:
    (sh, sm), (eh, em) = (int(t[0][:2]), int(t[0][3:])), (int(t[1][:2]), int(t[1][3:]))
    return ((eh * 60 + em) - (sh * 60 + sm)) / 60


@_memo_crop
def vote_times(crop: np.ndarray, prefer: tuple[str, str] | None = None) -> tuple[str, str] | None:
    """Most-voted explicit time range. ESA papers last 2 or 3 hours, so other durations are discarded;
    ties go to `prefer` (the page's header default)."""
    votes: dict[tuple[str, str], int] = defaultdict(int)
    variants = VARIANTS + [(1.0, 6), (2.0, 6)]
    reads = _POOL.map(
        lambda sp: parse_time_override(_ocr_variant(crop, TIME_WL, sp[0], sp[1])), variants
    )
    for t in reads:
        if t and _duration_h(t) in (2.0, 3.0):
            votes[t] += 1
    if not votes:
        return None
    best = max(votes.values())
    if prefer and votes.get(prefer, 0) == best:
        return prefer
    return max(votes, key=lambda k: votes[k])


# ---------------------------------------------------------------- page parsing

_TITLE_WORDS = re.compile(
    r"TIME\s*TABLE|SEMESTER|ASSESS|EXAMIN|UNIVERSITY|CAMPUS|THEORY|NOVEMBER|KLE|BHOOM|CONTROLLER",
    re.I,
)


def _program_from_header(head_lines: list[tuple[str, float]]) -> str | None:
    """Programme heading above the table: the last all-caps line that is not part of the title block,
    plus a following '(...)' continuation line (e.g. '(VLSI DESIGN AND TECHNOLOGY)')."""
    cands = []
    for i, (t, _) in enumerate(head_lines):
        letters = [c for c in t if c.isalpha()]
        if len(letters) < 6 or _TITLE_WORDS.search(t) or t.strip()[:1] == "(":
            continue
        if sum(c.isupper() for c in letters) / len(letters) >= 0.8:
            cands.append(i)
    if not cands:
        return None
    # A line that starts with a non-letter (OCR reads '(' as '{' etc.) continues the heading above it.
    start = cands[-1]
    while start > 0 and not head_lines[start][0].strip()[:1].isalpha() and start - 1 in cands:
        start -= 1
    text = " ".join(head_lines[k][0].strip() for k in range(start, cands[-1] + 1))
    nxt = cands[-1] + 1
    if nxt < len(head_lines) and head_lines[nxt][0].strip().startswith("("):
        text += " " + head_lines[nxt][0].strip()
    return re.sub(r"^(DEPARTMENT|SCHOOL) OF\s*", "", text, flags=re.I).strip() or None


def parse_page(gray: np.ndarray, page_no: int) -> dict[str, Any]:
    _WORD_CACHE.clear()
    _MEMO.clear()
    g = deskew(gray)
    found = find_table(g)
    if found is None:
        return {"page": page_no, "error": "no table", "entries": []}
    x0, y0, x1, y1, hy, vx, hl, vl = found
    if len(vx) < 2 or len(hy) < 3:
        return {"page": page_no, "error": "no table", "entries": []}
    g = erase_rules(g, hl, vl)
    head_lines = ocr_lines(g[0:y0, :])
    head_text = " ".join(t for t, _ in head_lines)
    campus = "Hubballi" if re.search(r"hubb?a?l+i", head_text, re.I) else None
    sem = None
    for t, _ in head_lines:
        sem = semester_from(t) or sem
    dept = _program_from_header(head_lines)

    hy = sorted(hy)
    default_times = vote_times(g[hy[0] + 4 : hy[1] - 4, vx[-2] + 4 : vx[-1] - 4]) or DEFAULT_TIMES
    # Note: the header default is read first; per-row times below prefer it only on ties.

    date_cells: list[dict[str, Any]] = []
    course_cells: list[dict[str, Any]] = []
    timing_cells: list[dict[str, Any]] = []
    for s, e in _merged_spans(hl, hy, vx[0], vx[1]):
        crop = g[hy[s - 1] + 4 : hy[e] - 4, vx[0] + 4 : vx[1] - 4]
        date_cells.append(
            {"span": (s, e), "crop": crop, "text": " ".join(t for t, _ in ocr_lines(crop))}
        )
    cx0, cx1 = vx[-2], vx[-1]
    for s, e in _merged_spans(hl, hy, cx0, cx1):
        crop = g[hy[s - 1] + 4 : hy[e] - 4, cx0 + 4 : cx1 - 4]
        course_cells.append(
            {"span": (s, e), "crop": crop, "text": " ".join(t for t, _ in ocr_lines(crop))}
        )
    if len(vx) >= 4:
        for s, e in _merged_spans(hl, hy, vx[1], vx[2]):
            crop = g[hy[s - 1] + 4 : hy[e] - 4, vx[1] + 4 : vx[2] - 4]
            timing_cells.append({"span": (s, e), "crop": crop})

    entries: list[dict[str, Any]] = []
    for cc in course_cells:
        s, e = cc["span"]
        if s == 1:  # header band
            continue
        dc = next((d for d in date_cells if d["span"][0] <= s <= d["span"][1]), None)
        tc = next((t for t in timing_cells if t["span"][0] <= s <= t["span"][1]), None)
        date_votes = vote_date_cands(dc["crop"]) if dc else {}
        if not date_votes and dc:
            fb = parse_date_text(dc["text"])
            date_votes = {fb: 1} if fb else {}
        weekday = weekday_from(dc["text"]) if dc else None
        votes = vote_codes(cc["crop"])
        codes_v = [(c, v) for c, v in votes if v >= CODE_MIN_VOTES][:4] or votes[:1]
        codes = [c for c, _ in codes_v]
        if not codes:
            fallback = []
            for tok in re.split(r"[\s()\[\],/]+", cc["text"]):
                fixed = fix_code(tok) if len(tok) == 9 else None
                if fixed and fixed not in fallback:
                    fallback.append(fixed)
            codes_v = [(c, 0) for c in fallback[:1]]
            codes = [c for c, _ in codes_v]
        timing = (
            (vote_times(tc["crop"], default_times) if tc else None)
            or vote_times(cc["crop"], default_times)
            or default_times
        )
        name = clean_name(cc["text"], codes)
        rows: list[tuple[str | None, int]] = [*codes_v] or [(None, 0)]
        for code, vcount in rows:
            entries.append(
                {
                    "page": page_no,
                    "campus": campus,
                    "joint": len(codes_v) > 1,
                    "time_override": (timing[0], timing[1]) != tuple(default_times),
                    "default_times": tuple(default_times),
                    "department": dept or "",
                    "semester": sem,
                    "date_votes": {d.isoformat(): v for d, v in date_votes.items()},
                    "date": None,
                    "weekday": weekday,
                    "code": code,
                    "code_votes": vcount,
                    "subject_name": name,
                    "start_time": timing[0],
                    "end_time": timing[1],
                    "session": "Afternoon" if int(timing[0][:2]) >= 12 else "Morning",
                }
            )
    return {"page": page_no, "header": " | ".join(t for t, _ in head_lines), "entries": entries}


# ---------------------------------------------------------------- document-level resolution


def _one_digit_neighbours(iso: str) -> list[str]:
    out = []
    for i, ch in enumerate(iso):
        if not ch.isdigit():
            continue
        for dgt in "0123456789":
            if dgt == ch:
                continue
            cand = iso[:i] + dgt + iso[i + 1 :]
            try:
                dt.date.fromisoformat(cand)
            except ValueError:
                continue
            out.append(cand)
    return out


def _hamming1(a: str, b: str) -> bool:
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b, strict=True)) == 1


def resolve(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    WD = WEEKDAYS
    # Dates: score candidates by vote count, printed weekday and the dominant (year, month).
    first: Counter[Any] = Counter()
    for e in entries:
        if e["date_votes"]:
            d = dt.date.fromisoformat(max(e["date_votes"], key=e["date_votes"].get))
            first[(d.year, d.month)] += 1
    dom = first.most_common(1)[0][0] if first else None
    for e in entries:
        if not e["date_votes"]:
            continue
        best, score = None, -1e9
        cands = {iso: float(v) for iso, v in e["date_votes"].items()}
        # One-digit OCR neighbours of each read date are candidates too (0 votes); they only win
        # when they agree with the printed weekday and the dominant month.
        for iso in list(e["date_votes"]):
            for nb in _one_digit_neighbours(iso):
                cands.setdefault(nb, 0.0)
        for iso, v in cands.items():
            d = dt.date.fromisoformat(iso)
            wd_ok = bool(e["weekday"]) and WD[d.weekday()] == e["weekday"]
            in_dom = bool(dom) and (d.year, d.month) == dom
            if v == 0 and not (in_dom and (wd_ok or not e["weekday"])):
                continue
            sc = v + 5 * wd_ok + 4 * in_dom
            if sc > score:
                best, score = iso, sc
        if best is None:
            best = max(e["date_votes"], key=e["date_votes"].get)
        e["date"] = best
        e["weekday_ok"] = (
            bool(e["weekday"]) and WD[dt.date.fromisoformat(best).weekday()] == e["weekday"]
        )

    # Subject names: one canonical spelling per course code (only when the code repeats).
    names: dict[str, list[str]] = defaultdict(list)
    for e in entries:
        if e["code"]:
            names[e["code"]].append(e["subject_name"])
    for e in entries:
        if e["code"] and len(names[e["code"]]) >= 2:
            mode, mc = Counter(names[e["code"]]).most_common(1)[0]
            if (
                mc >= 2
                and difflib.SequenceMatcher(None, e["subject_name"].lower(), mode.lower()).ratio()
                >= 0.75
            ):
                e["subject_name"] = mode

    # Codes: fix a one-character misread only when the same subject name carries the close code
    # at least twice and the misread appears at most once. Different subjects are never merged.
    by_name: dict[str, Counter[str]] = defaultdict(Counter)
    for e in entries:
        if e["code"]:
            by_name[e["subject_name"].lower()][e["code"]] += 1
    for e in entries:
        c = e["code"]
        if not c:
            continue
        cnt = by_name[e["subject_name"].lower()]
        if cnt[c] >= 2:
            continue
        better = [k for k, v in cnt.items() if _hamming1(k, c) and v >= 2]
        if better:
            e["code"] = max(better, key=lambda k: cnt[k])
            e["code_corrected"] = True
    for e in entries:
        conf_code = min(1.0, e["code_votes"] / CONF_FULL_VOTES)
        conf_date = 1.0 if e.get("weekday_ok") else (0.7 if e["date"] else 0.0)
        e["confidence"] = round(conf_code * conf_date, 3) if e["code"] else 0.0
    return entries


def extract_rows(
    data: bytes, dpi: int = 300, pages: list[int] | None = None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """All timetable rows in a scanned PDF. Returns (rows, page_reports). Pages are 1-based."""
    import io

    import pdfplumber

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        n_pages = len(pdf.pages)
    import os
    from concurrent.futures import ThreadPoolExecutor

    def _one(page_no: int) -> dict[str, Any]:
        return parse_page(render_gray(data, page_no - 1, dpi=dpi), page_no)

    page_nos = pages or list(range(1, n_pages + 1))
    workers = max(1, min(4, os.cpu_count() or 1, len(page_nos)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(_one, page_nos))
    reports, rows = [], []
    for rep in results:
        reports.append(
            {k: v for k, v in rep.items() if k != "entries"} | {"rows": len(rep["entries"])}
        )
        rows.extend(rep["entries"])
    rows = resolve(rows)
    for r in rows:
        r.pop("date_votes", None)
    return [r for r in rows if r["code"] or r["subject_name"]], reports


def is_verified(row: dict[str, Any]) -> bool:
    """A row passes the checks we can make without an answer key: the code won its vote, the date
    agrees with the printed weekday, and a subject name was read."""
    return (
        bool(row.get("code"))
        and bool(row.get("weekday_ok"))
        and row.get("code_votes", 0) >= CODE_MIN_VOTES
        and bool(row.get("subject_name"))
    )


def accuracy_estimate(rows: list[dict[str, Any]]) -> float:
    """Share of extracted course rows that pass `is_verified` (0.0 when nothing was read).

    This is a proxy for accuracy, not accuracy itself. On the Hubballi fixture it tracks the true
    figure closely: 90% verified, about 91% of verified rows correct against the answer key."""
    coded = [r for r in rows if r.get("code")]
    if not coded:
        return 0.0
    return sum(is_verified(r) for r in coded) / len(coded)


def rows_to_lines(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Text lines the timetable parser understands: date, weekday, printed time, name and code."""
    lines = []
    for r in rows:
        if not r["code"]:
            continue
        date_txt = ""
        if r.get("date"):
            d = dt.date.fromisoformat(r["date"])
            date_txt = f"{d:%d/%m/%Y} ({d:%A})"
        text = (
            f"{date_txt} {to_12h(r['start_time'])} to {to_12h(r['end_time'])} "
            f"{r['subject_name']} {r['code']}"
        ).strip()
        lines.append({"text": text, "confidence": float(r.get("confidence", 0.0))})
    return lines


# ---------------------------------------------------------------- 12A: tags, allow-list, merge, duration

# Decision 18: allow-list seed. True = imported into the live timetable; False = listed but off.
DEFAULT_ALLOW_LIST = {
    "Computer Science and Engineering": True,
    "Electronics and Communication Engineering": True,
    "Electrical and Electronics Engineering": True,
    "Mechanical Engineering": True,
    "Civil Engineering": True,
    "Chemical Engineering": True,
    "Biochemical Engineering": True,
    "Bachelor of Computer Applications": True,
    "Master of Computer Applications": True,
    "Master of Business Administration": True,
    "Bachelor of Commerce": False,
    "Bachelor of Business Administration": False,
}
# Decision 19: paper marks -> duration hours (admin-editable). Other values fall back to the credits rule.
DEFAULT_DURATION_BY_MARKS = {"100": 3, "60": 2}
_ROMAN_OF = {v: k for k, v in ROMAN.items()}


def match_program(department: str, allow: dict[str, bool]) -> tuple[str | None, bool]:
    """Longest allow-list key contained in the department text. Unknown programs are not allowed."""
    text = " ".join(re.findall(r"[a-z]+", department.lower()))
    best = None
    for key in allow:
        k = " ".join(re.findall(r"[a-z]+", key.lower()))
        if k in text and (best is None or len(key) > len(best)):
            best = key
    if best is None:
        return None, False
    return best, bool(allow[best])


def paper_duration_hours(
    marks: int | None, by_marks: dict[str, float], fallback_hours: float | None
) -> float | None:
    """Duration from paper marks (decision 19); the credits rule is only the fallback when marks are missing."""
    if marks is not None and str(marks) in by_marks:
        return float(by_marks[str(marks)])
    return fallback_hours


def duration_warning(printed: tuple[str, str], rule_hours: float | None) -> str | None:
    """Warning text when the printed time disagrees with the marks rule (the printed time is kept as override)."""
    if rule_hours is None:
        return None
    (sh, sm), (eh, em) = (
        (int(printed[0][:2]), int(printed[0][3:])),
        (int(printed[1][:2]), int(printed[1][3:])),
    )
    printed_h = ((eh * 60 + em) - (sh * 60 + sm)) / 60
    if abs(printed_h - rule_hours) > 1e-6:
        return f"printed time is {printed_h:g} h; paper marks give {rule_hours:g} h"
    return None


def plan_rows(
    rows: list[dict[str, Any]],
    allow: dict[str, bool],
    known_codes: set[str],
    *,
    academic_year: str,
    registration_semesters: dict[str, set[int]] | None = None,
    low_threshold: float = 0.8,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Structured OCR rows -> (timetable entries, import log).

    Tags (decision 17) are kept per entry. Rows from programs off the allow-list go to the import log,
    not into entries. Repeated papers (same code, date and shift on several department rows) merge into one
    entry that lists every department (#common); unmatched codes are kept and tagged #unmatched.
    """
    registration_semesters = registration_semesters or {}
    entries: list[dict[str, Any]] = []
    import_log: list[dict[str, Any]] = []
    for r in rows:
        code = r.get("code")
        if not code:
            continue
        program, allowed = match_program(r.get("department") or "", allow)
        sem = r.get("semester")
        sem_int = sem if isinstance(sem, int) else (ROMAN.get(str(sem)) if sem else None)
        shift = "AFTERNOON" if int(r["start_time"][:2]) >= 12 else "MORNING"
        tags = []
        if r.get("campus"):
            tags.append(f"#campus:{r['campus']}")
        tags.append(f"#program:{program or r.get('department') or '-'}")
        tags.append(f"#department:{r.get('department') or '-'}")
        if sem_int:
            tags.append(f"#semester:{_ROMAN_OF.get(sem_int, sem_int)}")
        tags.append(f"#cycle:{academic_year}")
        tags.append(f"#session:{shift.title()}")
        if sem_int and sem_int <= 2:
            tags.append("#common")  # first-year rows (decision 18)
        if r.get("joint"):
            tags.append("#joint")
        if r.get("time_override"):
            tags.append("#time-override")
        if code not in known_codes and known_codes:
            tags.append("#unmatched")
        regs = registration_semesters.get(code)
        if regs and sem_int and max(regs) < sem_int:
            tags.append("#backlog-candidate")
        entry = {
            "course_code": code,
            "subject_name": r.get("subject_name", ""),
            "date": r.get("date"),
            "shift": shift if r.get("date") else None,
            "start_time": r["start_time"],
            "end_time": r["end_time"],
            "department": r.get("department") or "",
            "departments": [r.get("department") or ""],
            "program": program,
            "semester": _ROMAN_OF.get(sem_int, sem_int) if sem_int else None,
            "confidence": float(r.get("confidence", 0.0)),
            "low_confidence": float(r.get("confidence", 0.0)) < low_threshold or not r.get("date"),
            "tags": tags,
            "source": "ocr",
        }
        if not allowed:
            import_log.append({**entry, "reason": "program not on the allow-list"})
            continue
        entries.append(entry)

    merged: dict[tuple[str, str | None, str | None], dict[str, Any]] = {}
    for e in entries:
        key = (e["course_code"], e["date"], e["shift"])
        if key not in merged:
            merged[key] = e
            continue
        m = merged[key]
        for d in e["departments"]:
            if d not in m["departments"]:
                m["departments"].append(d)
        m["tags"] = list(dict.fromkeys(m["tags"] + e["tags"]))
        m["confidence"] = min(m["confidence"], e["confidence"])
        m["low_confidence"] = m["low_confidence"] or e["low_confidence"]
    out = []
    for m in merged.values():
        if len(m["departments"]) > 1:
            m["tags"] = list(dict.fromkeys(m["tags"] + ["#common"]))
        out.append(m)
    return out, import_log
