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
from typing import List, Optional, Tuple

from PIL import Image

from app.knowledge_base import lookup_test
from app.models import LabTestInput, ParseUploadResponse

# Units ordered longest-first so compound units match cleanly.
KNOWN_UNITS = [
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
]

UNIT_PATTERN = "|".join(re.escape(u) for u in KNOWN_UNITS)

RANGE_RE = re.compile(
    r"(?:"
    r"\(?\s*(?:<=|>=|<|>|≤|≥)\s*\d+(?:\.\d+)?\s*\)?"
    r"|"
    r"\(?\s*\d+(?:\.\d+)?\s*(?:-|–|—|\bto\b)\s*\d+(?:\.\d+)?\s*\)?"
    r"|"
    r"(?:up\s+to|less\s+than|greater\s+than)\s+\d+(?:\.\d+)?"
    r")",
    re.IGNORECASE,
)

DATE_PATTERNS = [
    re.compile(
        r"(?:collection\s*date|reported\s*date|report\s*date|date\s*collected|specimen\s*date|date)\s*[:\-]\s*([A-Za-z0-9,/\-\s]{6,25})",
        re.IGNORECASE,
    ),
    re.compile(r"\b(\d{4}-\d{2}-\d{2})\b"),
    re.compile(r"\b(\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4})\b"),
]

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


def extract_report_date(text: str) -> Optional[str]:
    """Attempt to extract a report or collection date string from raw text."""
    for pattern in DATE_PATTERNS:
        m = pattern.search(text)
        if m:
            candidate = m.group(1).strip().splitlines()[0].strip()
            candidate = re.split(r"\s{2,}", candidate)[0].strip(" ,;")
            if 5 <= len(candidate) <= 24:
                return candidate
    return None


def _clean_range(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = cleaned[1:-1].strip()
    cleaned = cleaned.replace("≤", "<=").replace("≥", ">=")
    cleaned = re.sub(r"\bless\s+than\s+", "< ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bgreater\s+than\s+", "> ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bup\s+to\s+", "<= ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned


def _clean_test_name(raw: str) -> str:
    name = re.sub(r"[\*\:\|\t]+$", "", raw).strip(" -:\t")
    name = re.sub(r"\s{2,}", " ", name)
    return name


def _parse_single_line(line: str) -> Optional[LabTestInput]:
    stripped = line.strip()
    if len(stripped) < 4:
        return None
    lower = stripped.lower()
    if any(k in lower for k in SKIP_LINE_KEYWORDS):
        # Allow if the line clearly contains a known lab biomarker + number (e.g. "Test: Glucose 95")
        if not (lookup_test(stripped) and re.search(r"\d", stripped)):
            return None

    # Format 1: Delimited by pipes or tabs (e.g. "Hemoglobin | 13.4 | g/dL | 12.0 - 16.0")
    if "|" in stripped or "\t" in stripped:
        sep = "|" if "|" in stripped else "\t"
        parts = [p.strip() for p in stripped.split(sep) if p.strip()]
        if len(parts) >= 2:
            name = _clean_test_name(parts[0])
            val_part = parts[1]
            flag = None
            val_match = re.match(r"^([<>]?\s*\d+(?:\.\d+)?)\s*(H|L|High|Low|\*)?$", val_part, re.IGNORECASE)
            if val_match:
                val = val_match.group(1).replace(" ", "")
                flag = val_match.group(2)
                unit = parts[2] if len(parts) >= 3 else ""
                ref_range = _clean_range(parts[3]) if len(parts) >= 4 else ""
                if len(parts) == 3 and RANGE_RE.search(parts[2]):
                    ref_range = _clean_range(parts[2])
                    unit = ""
                if name and not name.isdigit():
                    return LabTestInput(
                        test_name=name,
                        value=val,
                        unit=unit,
                        reference_range=ref_range,
                        flag=flag,
                    )

    # Format 2: Tabular/space-separated lab line:
    # "<Test Name>   <Value> [Flag]  [Unit]   [Reference Range]"
    # Look for first standalone numeric measurement (not part of test name like "Vitamin B12" or "HbA1c" or "Free T4")
    # Strategy: iterate all number tokens; find the first number preceded by whitespace (or colon) that looks like a result value.
    token_matches = list(
        re.finditer(r"(?:^|[\s:])([<>]?\d+(?:\.\d+)?)(?=\s|$|,|/|[A-Za-z%])", stripped)
    )
    if not token_matches:
        return None

    for m in token_matches:
        start_idx = m.start(1)
        prefix = stripped[:start_idx].strip(" :-")
        if not prefix or len(prefix) < 2:
            continue
        # Guard against "Vitamin B" + "12", "Free T" + "4", "25-OH Vitamin D"
        if re.search(r"(?:\bB|\bT|\bA1c|\bOH|\b25-)$", prefix, re.IGNORECASE):
            continue
        # Must have at least one letter in the test name
        if not re.search(r"[A-Za-z]", prefix):
            continue

        value = m.group(1).strip()
        tail = stripped[m.end(1):].strip()

        # Check optional flag immediately after value
        flag = None
        flag_m = re.match(r"^(H|L|High|Low|\*+)\b\s*", tail, re.IGNORECASE)
        if flag_m and not re.match(rf"^(?:{UNIT_PATTERN})\b", tail, re.IGNORECASE):
            flag = flag_m.group(1)
            tail = tail[flag_m.end():].strip()

        # Extract reference range if present in tail
        ref_range = ""
        range_m = RANGE_RE.search(tail)
        if range_m:
            ref_range = _clean_range(range_m.group(0))
            tail_without_range = (tail[: range_m.start()] + " " + tail[range_m.end() :]).strip()
        else:
            tail_without_range = tail

        # Extract unit from remaining tail
        unit = ""
        unit_m = re.search(rf"\b({UNIT_PATTERN})\b|(%)", tail_without_range, re.IGNORECASE)
        if unit_m:
            unit = unit_m.group(1) or unit_m.group(2) or ""
        else:
            # Fallback: short token before range that looks like a unit (contains / or %)
            first_tok = tail_without_range.split()[0] if tail_without_range.split() else ""
            if "/" in first_tok or first_tok == "%":
                unit = first_tok

        # Only accept line if it either matched a reference range, a unit, or a known test in our KB
        known = lookup_test(prefix)
        if ref_range or unit or known:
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

    with tempfile.TemporaryDirectory(prefix="plainlabs_ocr_") as tmpdir:
        img_path = os.path.join(tmpdir, f"upload.{ext or 'png'}")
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
    return "", preview_data_url


def parse_uploaded_file(filename: str, content: bytes) -> ParseUploadResponse:
    """Parse an uploaded PDF, text/CSV, or image report without persisting anything."""
    lower_name = (filename or "").lower()

    if lower_name.endswith(".pdf") or content[:4] == b"%PDF":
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
        tests, report_date = parse_report_text(raw_text)
        status = "parsed" if tests else "partial"
        msg = (
            f"Extracted {len(tests)} lab measurement(s) from your PDF. Please review each row against your original report before explaining."
            if tests
            else "Text was extracted from the PDF, but no standard test rows were auto-detected. You can edit or add rows manually below."
        )
        return ParseUploadResponse(
            source_type="pdf",
            extraction_status=status,
            message=msg,
            report_date=report_date,
            raw_text_preview=raw_text[:2500],
            tests=tests,
        )

    if any(lower_name.endswith(ext) for ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff")):
        ext = lower_name.rsplit(".", 1)[-1]
        ocr_text, preview_url = _extract_image_ocr_ephemeral(content, ext)
        if ocr_text.strip():
            tests, report_date = parse_report_text(ocr_text)
            return ParseUploadResponse(
                source_type="image",
                extraction_status="parsed" if tests else "partial",
                message=(
                    f"Extracted {len(tests)} test row(s) from the image. Please verify every number against your image preview."
                    if tests
                    else "Text was read from the image, but no complete test rows were matched. Enter values using the side-by-side preview."
                ),
                report_date=report_date,
                raw_text_preview=ocr_text[:2500],
                image_data_url=preview_url,
                tests=tests,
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

    # Fallback: plain text / CSV
    try:
        raw_text = content.decode("utf-8")
    except UnicodeDecodeError:
        raw_text = content.decode("latin-1", errors="replace")

    tests, report_date = parse_report_text(raw_text)
    return ParseUploadResponse(
        source_type="text",
        extraction_status="parsed" if tests else "partial",
        message=(
            f"Parsed {len(tests)} test row(s) from the text file."
            if tests
            else "Could not auto-detect structured lab rows from this file. You can add rows manually below."
        ),
        report_date=report_date,
        raw_text_preview=raw_text[:2500],
        tests=tests,
    )
