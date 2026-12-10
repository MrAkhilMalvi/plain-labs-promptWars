"""FastAPI server for PlainLabs — privacy-first medical report explainer."""

import base64
from email.parser import BytesParser
from email.policy import default as email_policy
import os
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.analyzer import analyze_report, compare_reports
from app.knowledge_base import SAMPLE_REPORTS, get_autocomplete_catalog
from app.models import (
    AnalyzeRequest,
    AnalyzeResponse,
    CompareRequest,
    CompareResponse,
    ExportPdfRequest,
    ParseTextRequest,
    ParseUploadResponse,
)
from app.parser import parse_report_text, parse_uploaded_file
from app.pdf_tools import generate_sample_lab_pdf, generate_summary_pdf

MAX_UPLOAD_BYTES = 12 * 1024 * 1024  # 12 MB safety cap

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")

app = FastAPI(
    title="PlainLabs",
    description="Patient-friendly medical laboratory report explainer with strict privacy and safety guardrails.",
    version="1.0.0",
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class JsonUploadRequest(BaseModel):
    """Base64 file upload payload (avoids external multipart runtime dependencies)."""

    filename: str = Field(..., min_length=1, max_length=255)
    content_base64: str = Field(..., min_length=1)


def _extract_multipart_file(content_type: str, body: bytes) -> tuple[str, bytes]:
    """Parse a single uploaded file from a multipart/form-data request using Python stdlib."""
    header_bytes = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
    msg = BytesParser(policy=email_policy).parsebytes(header_bytes + body)
    if not msg.is_multipart():
        raise HTTPException(status_code=400, detail="Expected multipart/form-data payload.")
    for part in msg.iter_parts():
        filename = part.get_filename()
        if filename is not None:
            payload = part.get_payload(decode=True) or b""
            return filename, payload
    raise HTTPException(status_code=400, detail="No file part found in upload.")


@app.get("/", include_in_schema=False)
def serve_home() -> FileResponse:
    """Serve the PlainLabs single-page web application."""
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/api/health")
def health_check() -> dict:
    """Health check and runtime privacy capability metadata."""
    return {
        "status": "ok",
        "persistence": "none_ephemeral_only",
        "storage_on_disk": False,
    }


@app.get("/api/catalog")
def get_catalog(language: str = "en") -> dict:
    """Return supported lab tests for autocomplete and sample presets."""
    return {
        "tests": get_autocomplete_catalog(language),
        "samples": SAMPLE_REPORTS,
    }


@app.get("/api/sample-pdf/{preset_id}")
def download_sample_pdf(preset_id: str) -> Response:
    """Generate and return a synthetic sample lab report PDF for demo/testing."""
    if preset_id not in ("routine_blood_panel", "thyroid_energy_panel"):
        raise HTTPException(status_code=404, detail="Sample preset not found.")
    pdf_bytes = generate_sample_lab_pdf(preset_id)
    filename = f"plainlabs_{preset_id}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/parse-text", response_model=ParseUploadResponse)
def parse_text_endpoint(req: ParseTextRequest) -> ParseUploadResponse:
    """Parse pasted laboratory report text into structured test rows."""
    tests, report_date = parse_report_text(req.text)
    status = "parsed" if tests else "partial"
    msg = (
        f"Parsed {len(tests)} test row(s) from pasted text. Please verify each number before explaining."
        if tests
        else "Could not detect standard test rows in the pasted text. Try adding rows manually below."
    )
    return ParseUploadResponse(
        source_type="text",
        extraction_status=status,
        message=msg,
        report_date=report_date,
        raw_text_preview=req.text[:2500],
        tests=tests,
    )


@app.post("/api/parse-upload", response_model=ParseUploadResponse)
async def parse_upload_endpoint(request: Request) -> ParseUploadResponse:
    """Parse an uploaded PDF, image, or text file strictly in memory / ephemeral temp dir."""
    content_type = request.headers.get("content-type", "")
    body = await request.body()
    if len(body) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds 12 MB limit.")

    if "application/json" in content_type.lower():
        data = await request.json()
        parsed_req = JsonUploadRequest(**data)
        raw_b64 = parsed_req.content_base64
        if "," in raw_b64 and raw_b64.startswith("data:"):
            raw_b64 = raw_b64.split(",", 1)[1]
        try:
            file_bytes = base64.b64decode(raw_b64, validate=True)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid base64 file data.") from exc
        filename = parsed_req.filename
    elif "multipart/form-data" in content_type.lower():
        filename, file_bytes = _extract_multipart_file(content_type, body)
    else:
        filename = request.headers.get("x-filename", "report.pdf")
        file_bytes = body

    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(file_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds 12 MB limit.")

    return parse_uploaded_file(filename, file_bytes)


@app.post("/api/analyze", response_model=AnalyzeResponse)
def analyze_endpoint(req: AnalyzeRequest) -> AnalyzeResponse:
    """Explain structured lab test rows in plain language with range evaluation and doctor questions."""
    return analyze_report(req)


@app.post("/api/compare", response_model=CompareResponse)
def compare_endpoint(req: CompareRequest) -> CompareResponse:
    """Compare two dated lab reports where test names and units align."""
    return compare_reports(req)


@app.post("/api/export-pdf")
def export_pdf_endpoint(req: ExportPdfRequest) -> Response:
    """Generate a downloadable PDF summary for clinicians or caregivers."""
    pdf_bytes = generate_summary_pdf(req)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="PlainLabs_Summary.pdf"'},
    )


@app.post("/api/privacy/wipe-ack")
def privacy_wipe_ack() -> JSONResponse:
    """Confirm server retains zero uploaded or analyzed user data."""
    return JSONResponse(
        {
            "wiped": True,
            "server_retained_records": 0,
            "message": "PlainLabs stores zero reports on the server; clearing your browser session removes all local data.",
        }
    )
