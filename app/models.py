"""Pydantic data models for PlainLabs."""

from typing import List, Literal, Optional
from pydantic import BaseModel, Field


LanguageCode = Literal["en", "es", "hi"]
RangeStatus = Literal[
    "in_range",
    "below_range",
    "above_range",
    "range_not_provided",
    "qualitative",
]


class LabTestInput(BaseModel):
    """Single lab measurement entered manually or parsed from a report."""

    test_name: str = Field(..., min_length=1, max_length=120)
    value: str = Field(..., min_length=1, max_length=60)
    unit: str = Field(default="", max_length=40)
    reference_range: str = Field(default="", max_length=80)
    flag: Optional[str] = Field(default=None, max_length=20)


class AnalyzeRequest(BaseModel):
    """Request payload to explain a lab report."""

    report_title: Optional[str] = Field(default="Lab Report", max_length=120)
    report_date: Optional[str] = Field(default=None, max_length=40)
    language: LanguageCode = "en"
    tests: List[LabTestInput] = Field(..., min_length=1, max_length=100)


class GlossaryEntry(BaseModel):
    """Plain-language definition of a medical term referenced in the report."""

    term: str
    definition: str


class AnalyzedTestResult(BaseModel):
    """Explained lab test with range evaluation and visual gauge metadata."""

    id: str
    canonical_id: Optional[str] = None
    test_name: str
    display_name: str
    category: str
    value_raw: str
    numeric_value: Optional[float] = None
    unit: str
    reference_range_raw: str
    range_low: Optional[float] = None
    range_high: Optional[float] = None
    status: RangeStatus
    status_label: str
    near_boundary: bool = False
    gauge_percent: Optional[float] = None
    range_start_percent: Optional[float] = None
    range_end_percent: Optional[float] = None
    what_it_measures: str
    range_context: str
    common_non_diagnostic_factors: List[str] = Field(default_factory=list)
    questions: List[str] = Field(default_factory=list)
    matched_known_test: bool = False


class DoctorQuestion(BaseModel):
    """Neutral appointment question linked to a test or general context."""

    id: str
    category: str
    related_test: Optional[str] = None
    question: str
    priority: Literal["high", "standard"] = "standard"


class AnalyzeResponse(BaseModel):
    """Complete structured, patient-friendly explanation of a lab report."""

    report_title: str
    report_date: Optional[str] = None
    language: LanguageCode
    disclaimer: str
    summary_headline: str
    summary_details: str
    counts: dict
    results: List[AnalyzedTestResult]
    doctor_questions: List[DoctorQuestion]
    glossary: List[GlossaryEntry]


class CompareRequest(BaseModel):
    """Request payload to compare two dated lab reports."""

    language: LanguageCode = "en"
    earlier_label: str = Field(default="Earlier Report", max_length=80)
    earlier_date: Optional[str] = Field(default=None, max_length=40)
    earlier_tests: List[LabTestInput] = Field(..., min_length=1, max_length=100)
    recent_label: str = Field(default="More Recent Report", max_length=80)
    recent_date: Optional[str] = Field(default=None, max_length=40)
    recent_tests: List[LabTestInput] = Field(..., min_length=1, max_length=100)


class ComparisonItem(BaseModel):
    """Side-by-side comparison for one matched test across two dates."""

    canonical_id: str
    display_name: str
    category: str
    unit_earlier: str
    unit_recent: str
    units_match: bool
    earlier_value_raw: str
    recent_value_raw: str
    earlier_numeric: Optional[float] = None
    recent_numeric: Optional[float] = None
    earlier_status: RangeStatus
    recent_status: RangeStatus
    earlier_status_label: str
    recent_status_label: str
    reference_range_used: str
    absolute_change: Optional[float] = None
    percent_change: Optional[float] = None
    direction: Literal["increased", "decreased", "unchanged", "unit_mismatch", "non_numeric"]
    trend_summary: str
    question: Optional[str] = None


class CompareResponse(BaseModel):
    """Structured comparison between two lab reports."""

    language: LanguageCode
    disclaimer: str
    earlier_label: str
    earlier_date: Optional[str] = None
    recent_label: str
    recent_date: Optional[str] = None
    headline: str
    matched_count: int
    unit_mismatch_count: int
    unmatched_earlier: List[str]
    unmatched_recent: List[str]
    comparisons: List[ComparisonItem]
    comparison_questions: List[str]


class ParseTextRequest(BaseModel):
    """Raw pasted report text to parse into structured rows."""

    text: str = Field(..., min_length=1, max_length=100000)


class ParseUploadResponse(BaseModel):
    """Response from parsing a PDF, text, or image report."""

    source_type: Literal["pdf", "text", "image"]
    extraction_status: Literal["parsed", "partial", "ocr_unavailable", "empty"]
    message: str
    report_date: Optional[str] = None
    raw_text_preview: str = ""
    image_data_url: Optional[str] = None
    tests: List[LabTestInput] = Field(default_factory=list)


class ExportPdfRequest(BaseModel):
    """Payload to generate a printable clinician/caregiver PDF handout."""

    analysis: AnalyzeResponse
    selected_questions: List[str] = Field(default_factory=list)
    patient_notes: Optional[str] = Field(default=None, max_length=1500)
