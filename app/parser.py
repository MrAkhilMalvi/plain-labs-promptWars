"""Ephemeral parser for uploaded PDFs, images, and pasted laboratory report text.

Privacy design: Uploaded bytes are processed strictly in memory or inside an
ephemeral TemporaryDirectory that is deleted immediately upon function exit.
Nothing is persisted to disk or logged.
"""

import base64
import io
import os
import re
import shutil
import subprocess
import tempfile
from typing import List, Literal, Optional, Tuple

from PIL import Image

from app.knowledge_base import lookup_test
from app.models import LabTestInput, ParseUploadResponse

# Units ordered longest-first so compound units match cleanly.
KNOWN_UNITS = (
    "mL/min/1.73m2",
    "mL/min/1.73 m2",
    "million/uL",
    "10^3/uL",
    "10^6/uL",
    "10*3/uL",
    "10*6/uL",
    "cells/uL",
    "uIU/mL",
    "mIU/mL",
    "mIU/L",
    "mmol/L",
    "umol/L",
    "mg/dL",
    "ug/dL",
    "ng/mL",
    "ng/dL",
    "pg/mL",
    "IU/L",
    "g/dL",
    "g/L",
    "K/uL",
    "M/uL",
    "U/L",
    "fL",
    "pg",
    "%",
)

UNIT_PATTERN = "|".join(re.escape(u) for u in KNOWN_UNITS)

_UNIT_START_RE = re.compile(rf"^(?:{UNIT_PATTERN})\b", re.IGNORECASE)
_UNIT_SEARCH_RE = re.compile(rf"\b({UNIT_PATTERN})\b|(%)", re.IGNORECASE)
_DELIM_VAL_RE = re.compile(
    r"^([<>≤≥]?\s*\d+(?:,\d{3})*(?:\.\d+)?)\s*(H|L|High|Low|\*+)?$",
    re.IGNORECASE,
)
_SPACE_TOKEN_RE = re.compile(
    r"(?:^|[\s:])([<>≤≥]?\d+(?:,\d{3})*(?:\.\d+)?)(?=\s|$|,|/|[A-Za-z%])"
)
_NAME_SUFFIX_GUARD_RE = re.compile(r"(?:\bB|\bT|\bA1c|\bOH|\b25-)$", re.IGNORECASE)
_HAS_ALPHA_RE = re.compile(r"[A-Za-z]")
_FLAG_RE = re.compile(r"^(H|L|High|Low|\*+)\b\s*", re.IGNORECASE)
_CLEAN_NAME_END_RE = re.compile(r"[\*\:\|\t]+$")
_MULTI_SPACE_RE = re.compile(r"\s{2,}")
_WHITESPACE_RE = re.compile(r"\s+")
_LESS_THAN_RE = re.compile(r"\bless\s+than\s+", re.IGNORECASE)
_GREATER_THAN_RE = re.compile(r"\bgreater\s+than\s+", re.IGNORECASE)
_UP_TO_RE = re.compile(r"\bup\s+to\s+", re.IGNORECASE)

RANGE_RE = re.compile(
    r"(?:"
    r"\(?\s*(?:<=|>=|<|>|≤|≥)\s*\d+(?:,\d{3})*(?:\.\d+)?\s*\)?"
    r"|"
    r"\(?\s*\d+(?:,\d{3})*(?:\.\d+)?\s*(?:-|–|—|\bto\b)\s*\d+(?:,\d{3})*(?:\.\d+)?\s*\)?"
    r"|"
    r"(?:up\s+to|less\s+than|greater\s+than)\s+\d+(?:,\d{3})*(?:\.\d+)?"
    r")",
    re.IGNORECASE,
)

DATE_PATTERNS = (
    re.compile(
        r"(?:collection\s*date|reported\s*date|report\s*date|date\s*collected|specimen\s*date|date)\s*[:\-]\s*([A-Za-z0-9,/\-\s]{6,25})",
        re.IGNORECASE,
    ),
    re.compile(r"\b(\d{4}-\d{2}-\d{2})\b"),
    re.compile(r"\b(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4})\b"),
)

SKIP_LINE_KEYWORDS = (
    "patient name",
    "dob",
    "date of birth",
    "physician",
    "doctor",
    "labcorp",
    "quest diagnostics",
    "reference range",
    "test name",
    "specimen",
    "accession",
    "page ",
    "printed",
    "phone",
    "address",
    "disclaimer",
    "clia",
    "ordered by",
)

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff")


def extract_report_date(text: str) -> Optional[str]:
    """Attempt to extract a report or collection date string from raw text."""
    for pattern in DATE_PATTERNS:
        m = pattern.search(text)
        if m:
            candidate = m.group(1).strip().splitlines()[0].strip()
            candidate = _MULTI_SPACE_RE.split(candidate)[0].strip(" ,;")
            if 5 <= len(candidate) <= 24:
                return candidate
    return None


def _clean_range(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = cleaned[1:-1].strip()
    cleaned = cleaned.replace("≤", "<=").replace("≥", ">=")
    cleaned = _LESS_THAN_RE.sub("< ", cleaned)
    cleaned = _GREATER_THAN_RE.sub("> ", cleaned)
    cleaned = _UP_TO_RE.sub("<= ", cleaned)
    return _WHITESPACE_RE.sub(" ", cleaned)


def _clean_test_name(raw: str) -> str:
    name = _CLEAN_NAME_END_RE.sub("", raw).strip(" -:\t")
    return _MULTI_SPACE_RE.sub(" ", name)


def _parse_delimited_line(stripped: str) -> Optional[LabTestInput]:
    """Parse pipe- or tab-delimited laboratory rows."""
    sep = "|" if "|" in stripped else "\t"
    parts = [p.strip() for p in stripped.split(sep) if p.strip()]
    if len(parts) < 2:
        return None
    name = _clean_test_name(parts[0])
    val_match = _DELIM_VAL_RE.match(parts[1])
    if not val_match or not name or name.isdigit():
        return None

    val = val_match.group(1).replace(" ", "")
    flag = val_match.group(2)
    unit = parts[2] if len(parts) >= 3 else ""
    ref_range = _clean_range(parts[3]) if len(parts) >= 4 else ""
    if len(parts) == 3 and RANGE_RE.search(parts[2]):
        ref_range = _clean_range(parts[2])
        unit = ""
    return LabTestInput(
        test_name=name,
        value=val,
        unit=unit,
        reference_range=ref_range,
        flag=flag,
    )


def _parse_single_line(line: str) -> Optional[LabTestInput]:
    stripped = line.strip()
    if len(stripped) < 4:
        return None
    lower = stripped.lower()
    if any(k in lower for k in SKIP_LINE_KEYWORDS):
        # Allow if the line clearly contains a known lab biomarker + number (e.g. "Test: Glucose 95")
        if not (any(ch.isdigit() for ch in stripped) and lookup_test(stripped)):
            return None

    if "|" in stripped or "\t" in stripped:
        delimited = _parse_delimited_line(stripped)
        if delimited:
            return delimited

    # Tabular/space-separated lab line: "<Test Name> <Value> [Flag] [Unit] [Reference Range]"
    token_matches = _SPACE_TOKEN_RE.finditer(stripped)
    for m in token_matches:
        start_idx = m.start(1)
        prefix = stripped[:start_idx].strip(" :-")
        if len(prefix) < 2:
            continue
        if _NAME_SUFFIX_GUARD_RE.search(prefix):
            continue
        if not _HAS_ALPHA_RE.search(prefix):
            continue

        value = m.group(1).strip()
        tail = stripped[m.end(1) :].strip()

        flag = None
        flag_m = _FLAG_RE.match(tail)
        if flag_m and not _UNIT_START_RE.match(tail):
            flag = flag_m.group(1)
            tail = tail[flag_m.end() :].strip()

        ref_range = ""
        range_m = RANGE_RE.search(tail)
        if range_m:
            ref_range = _clean_range(range_m.group(0))
            tail_without_range = (tail[: range_m.start()] + " " + tail[range_m.end() :]).strip()
        else:
            tail_without_range = tail

        unit = ""
        unit_m = _UNIT_SEARCH_RE.search(tail_without_range)
        if unit_m:
            unit = unit_m.group(1) or unit_m.group(2) or ""
        elif tail_without_range:
            first_tok = tail_without_range.split(None, 1)[0]
            if "/" in first_tok or first_tok == "%":
                unit = first_tok

        if ref_range or unit or lookup_test(prefix):
            return LabTestInput(
                test_name=_clean_test_name(prefix),
                value=value,
                unit=unit,
                reference_range=ref_range,
                flag=flag,
            )

    return None


def parse_report_text(raw_text: str) -> Tuple[List[LabTestInput], Optional[str]]:
    """Parse raw text extracted from a PDF, OCR output, or pasted portal text."""
    results: List[LabTestInput] = []
    seen_keys = set()
    report_date = extract_report_date(raw_text)

    for line in raw_text.splitlines():
        parsed = _parse_single_line(line)
        if parsed:
            dedup_key = (parsed.test_name.lower(), parsed.value)
            if dedup_key not in seen_keys:
                seen_keys.add(dedup_key)
                results.append(parsed)

    return results, report_date


def _extract_pdf_text_ephemeral(pdf_bytes: bytes) -> str:
    """Extract text from PDF bytes using pdftotext or in-memory pypdf fallback."""
    if shutil.which("pdftotext"):
        try:
            with tempfile.TemporaryDirectory(prefix="plainlabs_ephemeral_") as tmpdir:
                pdf_path = os.path.join(tmpdir, "report.pdf")
                with open(pdf_path, "wb") as fh:
                    fh.write(pdf_bytes)
                proc = subprocess.run(
                    ["pdftotext", "-layout", pdf_path, "-"],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                with open(pdf_path, "wb") as fh:
                    fh.write(b"\x00" * min(len(pdf_bytes), 4096))
                if proc.returncode == 0 and (proc.stdout or "").strip():
                    return proc.stdout
        except (subprocess.SubprocessError, OSError):
            pass

    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(pdf_bytes))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(pages)
    except Exception:
        return ""


def _extract_image_ocr_ephemeral(image_bytes: bytes, ext: str) -> Tuple[str, Optional[str]]:
    """Run tesseract OCR if available; always build a safe preview data URL."""
    preview_data_url: Optional[str] = None
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            img_rgb = img.convert("RGB")
            img_rgb.thumbnail((1400, 1400))
            buf = io.BytesIO()
            img_rgb.save(buf, format="JPEG", quality=85)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            preview_data_url = f"data:image/jpeg;base64,{b64}"
    except Exception:
        preview_data_url = None

    tesseract_bin = shutil.which("tesseract")
    if not tesseract_bin:
        return "", preview_data_url

    safe_ext = re.sub(r"[^a-z0-9]", "", ext.lower()) or "png"
    try:
        with tempfile.TemporaryDirectory(prefix="plainlabs_ocr_") as tmpdir:
            img_path = os.path.join(tmpdir, f"upload.{safe_ext}")
            with open(img_path, "wb") as fh:
                fh.write(image_bytes)
            proc = subprocess.run(
                [tesseract_bin, img_path, "stdout"],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            if proc.returncode == 0:
                return proc.stdout or "", preview_data_url
    except (subprocess.SubprocessError, OSError):
        pass
    return "", preview_data_url


def _build_text_response(
    source_type: Literal["pdf", "text", "image"],
    raw_text: str,
    parsed_msg: str,
    partial_msg: str,
    image_data_url: Optional[str] = None,
) -> ParseUploadResponse:
    """Parse extracted text and construct a standardized ParseUploadResponse."""
    tests, report_date = parse_report_text(raw_text)
    return ParseUploadResponse(
        source_type=source_type,
        extraction_status="parsed" if tests else "partial",
        message=parsed_msg.format(count=len(tests)) if tests else partial_msg,
        report_date=report_date,
        raw_text_preview=raw_text[:2500],
        image_data_url=image_data_url,
        tests=tests,
    )


def parse_uploaded_file(filename: str, content: bytes) -> ParseUploadResponse:
    """Parse an uploaded PDF, text/CSV, or image report without persisting anything."""
    safe_name = os.path.basename(filename or "").lower()

    if safe_name.endswith(".pdf") or content[:4] == b"%PDF":
        raw_text = _extract_pdf_text_ephemeral(content)
        if not raw_text.strip():
            return ParseUploadResponse(
                source_type="pdf",
                extraction_status="empty",
                message=(
                    "No selectable text was found in this PDF (it may be a scanned image PDF). "
                    "You can paste the text or enter values directly below."
                ),
                raw_text_preview="",
                tests=[],
            )
        return _build_text_response(
            source_type="pdf",
            raw_text=raw_text,
            parsed_msg="Extracted {count} lab measurement(s) from your PDF. Please review each row against your original report before explaining.",
            partial_msg="Text was extracted from the PDF, but no standard test rows were auto-detected. You can edit or add rows manually below.",
        )

    if safe_name.endswith(IMAGE_EXTENSIONS):
        ext = safe_name.rsplit(".", 1)[-1]
        ocr_text, preview_url = _extract_image_ocr_ephemeral(content, ext)
        if ocr_text.strip():
            return _build_text_response(
                source_type="image",
                raw_text=ocr_text,
                parsed_msg="Extracted {count} test row(s) from the image. Please verify every number against your image preview.",
                partial_msg="Text was read from the image, but no complete test rows were matched. Enter values using the side-by-side preview.",
                image_data_url=preview_url,
            )
        return ParseUploadResponse(
            source_type="image",
            extraction_status="ocr_unavailable",
            message=(
                "Automatic image OCR is not installed on this server, so your image is shown side-by-side below "
                "for quick, accurate transcription. No image copy is saved."
            ),
            image_data_url=preview_url,
            tests=[],
        )

    try:
        raw_text = content.decode("utf-8")
    except UnicodeDecodeError:
        raw_text = content.decode("latin-1", errors="replace")

    return _build_text_response(
        source_type="text",
        raw_text=raw_text,
        parsed_msg="Parsed {count} test row(s) from the text file.",
        partial_msg="Could not auto-detect structured lab rows from this file. You can add rows manually below.",
    )
