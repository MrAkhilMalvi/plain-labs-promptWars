"""PDF generation utilities for sample lab reports and clinician-ready summary exports."""

import io
import os
from html import escape
from typing import Tuple

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.knowledge_base import SAMPLE_REPORTS
from app.models import ExportPdfRequest


def _register_fonts() -> Tuple[str, str]:
    """Register Unicode-friendly TrueType fonts if present on the host."""
    sans_regular = "/usr/share/fonts/truetype/freefont/FreeSans.ttf"
    sans_bold = "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"
    if os.path.exists(sans_regular) and os.path.exists(sans_bold):
        if "PlainSans" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("PlainSans", sans_regular))
            pdfmetrics.registerFont(TTFont("PlainSansBold", sans_bold))
        return "PlainSans", "PlainSansBold"
    return "Helvetica", "Helvetica-Bold"


def generate_sample_lab_pdf(preset_id: str) -> bytes:
    """Create a realistic sample laboratory PDF report for testing real PDF extraction."""
    preset = SAMPLE_REPORTS.get(preset_id) or SAMPLE_REPORTS["routine_blood_panel"]
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    width, height = letter

    # Header
    c.setFillColor(colors.HexColor("#0F766E"))
    c.rect(0, height - 1.05 * inch, width, 1.05 * inch, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 17)
    c.drawString(0.65 * inch, height - 0.52 * inch, "CLEARVIEW DIAGNOSTICS — SAMPLE LAB REPORT")
    c.setFont("Helvetica", 10)
    c.drawString(0.65 * inch, height - 0.78 * inch, "Fictional Demo Specimen for PlainLabs Educational Testing")

    # Metadata block
    c.setFillColor(colors.HexColor("#0F172A"))
    y = height - 1.45 * inch
    c.setFont("Helvetica-Bold", 10)
    c.drawString(0.65 * inch, y, f"Panel: {preset['title']['en']}")
    c.setFont("Helvetica", 10)
    c.drawString(0.65 * inch, y - 16, f"Collection Date: {preset['report_date']}")
    c.drawString(3.5 * inch, y - 16, "Specimen Type: Serum / Whole Blood (Fasting)")

    # Column headers using monospace-like alignment so pdftotext -layout preserves columns cleanly
    y -= 48
    c.setFillColor(colors.HexColor("#F1F5F9"))
    c.rect(0.6 * inch, y - 6, width - 1.2 * inch, 22, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#334155"))
    c.setFont("Courier-Bold", 9.5)
    c.drawString(0.68 * inch, y + 2, f"{'TEST NAME':<26} {'RESULT':<10} {'UNIT':<14} {'REFERENCE RANGE'}")

    y -= 24
    c.setFont("Courier", 9.5)
    for row in preset["tests"]:
        c.setFillColor(colors.HexColor("#0F172A"))
        line = (
            f"{row['test_name']:<26} "
            f"{row['value']:<10} "
            f"{row['unit']:<14} "
            f"{row['reference_range']}"
        )
        c.drawString(0.68 * inch, y, line)
        y -= 18

    # Footer disclaimer
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.line(0.65 * inch, 1.0 * inch, width - 0.65 * inch, 1.0 * inch)
    c.setFillColor(colors.HexColor("#475569"))
    c.setFont("Helvetica", 8.5)
    c.drawString(
        0.65 * inch,
        0.78 * inch,
        "Sample synthetic laboratory report for educational testing. Discuss real clinical results with a qualified clinician.",
    )
    c.showPage()
    c.save()
    return buf.getvalue()


def generate_summary_pdf(req: ExportPdfRequest) -> bytes:
    """Render a patient-friendly, clinician-shareable PDF explanation handout."""
    font_regular, font_bold = _register_fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=0.6 * inch,
        rightMargin=0.6 * inch,
        topMargin=0.55 * inch,
        bottomMargin=0.55 * inch,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "PLTitle",
        parent=styles["Heading1"],
        fontName=font_bold,
        fontSize=17,
        leading=21,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4,
    )
    sub_style = ParagraphStyle(
        "PLSub",
        parent=styles["Normal"],
        fontName=font_regular,
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor("#475569"),
        spaceAfter=10,
    )
    heading_style = ParagraphStyle(
        "PLHeading",
        parent=styles["Heading2"],
        fontName=font_bold,
        fontSize=12,
        leading=15,
        textColor=colors.HexColor("#0F766E"),
        spaceBefore=12,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "PLBody",
        parent=styles["Normal"],
        fontName=font_regular,
        fontSize=9.5,
        leading=13.5,
        textColor=colors.HexColor("#1E293B"),
        spaceAfter=5,
    )
    cell_style = ParagraphStyle(
        "PLCell",
        parent=styles["Normal"],
        fontName=font_regular,
        fontSize=8.5,
        leading=11.5,
        textColor=colors.HexColor("#0F172A"),
    )
    cell_bold = ParagraphStyle(
        "PLCellBold",
        parent=cell_style,
        fontName=font_bold,
    )
    disclaimer_style = ParagraphStyle(
        "PLDisclaimer",
        parent=styles["Normal"],
        fontName=font_regular,
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#7C2D12"),
    )

    analysis = req.analysis
    story = []

    story.append(Paragraph(f"PlainLabs — {escape(analysis.report_title)}", title_style))
    meta_parts = ["Patient & Caregiver Lab Summary"]
    if analysis.report_date:
        meta_parts.append(f"Report Date: {escape(analysis.report_date)}")
    story.append(Paragraph(" | ".join(meta_parts), sub_style))

    # Disclaimer box
    disc_tbl = Table([[Paragraph(escape(analysis.disclaimer), disclaimer_style)]], colWidths=[7.3 * inch])
    disc_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF7ED")),
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#FDBA74")),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(disc_tbl)
    story.append(Spacer(1, 10))

    # Executive Summary
    story.append(Paragraph("Summary Overview", heading_style))
    story.append(Paragraph(f"<b>{escape(analysis.summary_headline)}</b>", body_style))
    story.append(Paragraph(escape(analysis.summary_details), body_style))

    # Results Table
    story.append(Paragraph("Organized Results", heading_style))
    table_data = [
        [
            Paragraph("<b>Test</b>", cell_bold),
            Paragraph("<b>Result</b>", cell_bold),
            Paragraph("<b>Unit</b>", cell_bold),
            Paragraph("<b>Report Range</b>", cell_bold),
            Paragraph("<b>Status</b>", cell_bold),
        ]
    ]
    outside_row_indices = []
    for idx, res in enumerate(analysis.results, start=1):
        if res.status in ("above_range", "below_range"):
            outside_row_indices.append(idx)
        table_data.append(
            [
                Paragraph(escape(res.display_name), cell_style),
                Paragraph(escape(res.value_raw), cell_bold),
                Paragraph(escape(res.unit or "—"), cell_style),
                Paragraph(escape(res.reference_range_raw or "Not listed"), cell_style),
                Paragraph(escape(res.status_label), cell_style),
            ]
        )

    res_tbl = Table(
        table_data,
        colWidths=[2.15 * inch, 0.9 * inch, 1.0 * inch, 1.45 * inch, 1.8 * inch],
        repeatRows=1,
    )
    tbl_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F766E")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    for row_idx in outside_row_indices:
        tbl_cmds.append(("BACKGROUND", (0, row_idx), (-1, row_idx), colors.HexColor("#FEF3C7")))
    res_tbl.setStyle(TableStyle(tbl_cmds))
    story.append(res_tbl)

    # Plain-language notes
    story.append(Paragraph("Plain-Language Explanations", heading_style))
    for res in analysis.results:
        story.append(
            Paragraph(
                f"<b>{escape(res.display_name)}</b> ({escape(res.value_raw)} {escape(res.unit)}): "
                f"{escape(res.what_it_measures)} {escape(res.range_context)}",
                body_style,
            )
        )

    # Questions for the doctor
    questions_to_include = req.selected_questions or [q.question for q in analysis.doctor_questions]
    if questions_to_include:
        story.append(Paragraph("Questions for My Healthcare Appointment", heading_style))
        for q_text in questions_to_include:
            story.append(Paragraph(f"[  ] {escape(q_text)}", body_style))

    if req.patient_notes and req.patient_notes.strip():
        story.append(Paragraph("My Personal Notes & Symptoms to Mention", heading_style))
        story.append(Paragraph(escape(req.patient_notes.strip()), body_style))

    doc.build(story)
    return buf.getvalue()
