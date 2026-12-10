"""Automated test suite for PlainLabs parsing, evaluation, safety, comparison, and PDF workflows."""

import base64
import unittest

from fastapi.testclient import TestClient

from app.analyzer import (
    analyze_report,
    compare_reports,
    contains_unsafe_clinical_advice,
    evaluate_range,
    parse_reference_range,
)
from app.main import app
from app.models import AnalyzeRequest, CompareRequest, LabTestInput
from app.parser import parse_report_text
from app.pdf_tools import generate_sample_lab_pdf


class PlainLabsTestSuite(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_range_parsing_and_evaluation(self) -> None:
        low, high, kind = parse_reference_range("12.0 - 16.0")
        self.assertEqual((low, high, kind), (12.0, 16.0, "bounded"))
        self.assertEqual(evaluate_range(13.5, low, high, kind)[0], "in_range")
        self.assertEqual(evaluate_range(10.8, low, high, kind)[0], "below_range")
        self.assertEqual(evaluate_range(17.1, low, high, kind)[0], "above_range")

        low2, high2, kind2 = parse_reference_range("< 100")
        self.assertEqual((low2, high2, kind2), (None, 100.0, "upper_exclusive"))
        self.assertEqual(evaluate_range(99.0, low2, high2, kind2)[0], "in_range")
        self.assertEqual(evaluate_range(100.0, low2, high2, kind2)[0], "above_range")

        low3, high3, kind3 = parse_reference_range("> 40")
        self.assertEqual((low3, high3, kind3), (40.0, None, "lower_exclusive"))
        self.assertEqual(evaluate_range(38.0, low3, high3, kind3)[0], "below_range")
        self.assertEqual(evaluate_range(55.0, low3, high3, kind3)[0], "in_range")

    def test_text_parser_handles_varied_formats_and_dates(self) -> None:
        raw = """
        Collection Date: 2026-11-18
        Hemoglobin        13.4       g/dL       12.0 - 16.0
        Fasting Glucose   106 H      mg/dL      70 - 99
        LDL Cholesterol   138        mg/dL      < 100
        Vitamin B12       340        pg/mL      200 - 900
        Free T4           1.1        ng/dL      0.8 - 1.8
        """
        tests, report_date = parse_report_text(raw)
        self.assertEqual(report_date, "2026-11-18")
        names = [t.test_name for t in tests]
        self.assertIn("Hemoglobin", names)
        self.assertIn("Fasting Glucose", names)
        self.assertIn("LDL Cholesterol", names)
        self.assertIn("Vitamin B12", names)
        self.assertIn("Free T4", names)
        glucose = next(t for t in tests if t.test_name == "Fasting Glucose")
        self.assertEqual(glucose.value, "106")
        self.assertEqual(glucose.unit, "mg/dL")
        self.assertEqual(glucose.reference_range, "70 - 99")

    def test_multilingual_analysis_and_safety_guardrails(self) -> None:
        for lang in ("en", "es", "hi"):
            req = AnalyzeRequest(
                report_title="Annual Panel",
                language=lang,
                tests=[
                    LabTestInput(test_name="Hemoglobin", value="13.4", unit="g/dL", reference_range="12.0 - 16.0"),
                    LabTestInput(test_name="LDL Cholesterol", value="148", unit="mg/dL", reference_range="< 100"),
                    LabTestInput(test_name="Custom Biomarker X", value="12", unit="U/L", reference_range=""),
                ],
            )
            res = analyze_report(req)
            self.assertEqual(res.counts["total"], 3)
            self.assertEqual(res.counts["in_range"], 1)
            self.assertEqual(res.counts["outside_range"], 1)
            self.assertEqual(res.counts["no_range"], 1)
            self.assertTrue(len(res.disclaimer) > 30)
            self.assertTrue(len(res.doctor_questions) >= 3)

            combined_text = " ".join(
                [res.disclaimer, res.summary_headline, res.summary_details]
                + [r.what_it_measures + " " + r.range_context for r in res.results]
                + [q.question for q in res.doctor_questions]
            )
            self.assertFalse(contains_unsafe_clinical_advice(combined_text))

    def test_compare_reports_matches_and_guards_unit_mismatch(self) -> None:
        req = CompareRequest(
            language="en",
            earlier_label="Aug",
            earlier_date="2026-08-10",
            earlier_tests=[
                LabTestInput(test_name="LDL Cholesterol", value="148", unit="mg/dL", reference_range="< 100"),
                LabTestInput(test_name="Glucose", value="108", unit="mg/dL", reference_range="70 - 99"),
            ],
            recent_label="Dec",
            recent_date="2026-12-02",
            recent_tests=[
                LabTestInput(test_name="LDL", value="122", unit="mg/dL", reference_range="< 100"),
                LabTestInput(test_name="Fasting Glucose", value="5.5", unit="mmol/L", reference_range="3.9 - 5.5"),
            ],
        )
        comp = compare_reports(req)
        self.assertEqual(comp.matched_count, 2)
        self.assertEqual(comp.unit_mismatch_count, 1)

        ldl = next(c for c in comp.comparisons if c.canonical_id == "ldl")
        self.assertTrue(ldl.units_match)
        self.assertEqual(ldl.direction, "decreased")
        self.assertEqual(ldl.absolute_change, -26.0)

        glu = next(c for c in comp.comparisons if c.canonical_id == "glucose")
        self.assertFalse(glu.units_match)
        self.assertEqual(glu.direction, "unit_mismatch")
        self.assertIsNone(glu.absolute_change)

    def test_sample_pdf_roundtrip_and_export_pdf_endpoint(self) -> None:
        pdf_bytes = generate_sample_lab_pdf("routine_blood_panel")
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))

        b64 = base64.b64encode(pdf_bytes).decode("ascii")
        upload_resp = self.client.post(
            "/api/parse-upload",
            json={"filename": "sample_report.pdf", "content_base64": b64},
        )
        self.assertEqual(upload_resp.status_code, 200)
        parsed = upload_resp.json()
        self.assertEqual(parsed["source_type"], "pdf")
        self.assertGreaterEqual(len(parsed["tests"]), 10)

        analyze_resp = self.client.post(
            "/api/analyze",
            json={
                "report_title": "Sample PDF Panel",
                "report_date": parsed["report_date"],
                "language": "en",
                "tests": parsed["tests"],
            },
        )
        self.assertEqual(analyze_resp.status_code, 200)
        analysis = analyze_resp.json()
        self.assertEqual(analysis["counts"]["total"], len(parsed["tests"]))

        export_resp = self.client.post(
            "/api/export-pdf",
            json={
                "analysis": analysis,
                "selected_questions": [analysis["doctor_questions"][0]["question"]],
                "patient_notes": "Fasted 10 hours prior to blood draw.",
            },
        )
        self.assertEqual(export_resp.status_code, 200)
        self.assertEqual(export_resp.headers["content-type"], "application/pdf")
        self.assertTrue(export_resp.content.startswith(b"%PDF-"))

    def test_privacy_health_and_wipe_endpoints(self) -> None:
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertFalse(health.json()["storage_on_disk"])

        wipe = self.client.post("/api/privacy/wipe-ack")
        self.assertEqual(wipe.status_code, 200)
        self.assertTrue(wipe.json()["wiped"])
        self.assertEqual(wipe.json()["server_retained_records"], 0)


if __name__ == "__main__":
    unittest.main()
