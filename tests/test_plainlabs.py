"""Automated test suite for PlainLabs parsing, evaluation, safety, comparison, API, and accessibility."""

import base64
import io
import os
import re
import unittest

from fastapi.testclient import TestClient
from PIL import Image

from app.analyzer import (
    analyze_report,
    compare_reports,
    contains_unsafe_clinical_advice,
    evaluate_range,
    parse_numeric_value,
    parse_reference_range,
)
from app.knowledge_base import TESTS_DB, lookup_test
from app.main import STATIC_DIR, app
from app.models import AnalyzeRequest, CompareRequest, LabTestInput
from app.parser import parse_report_text, parse_uploaded_file
from app.pdf_tools import generate_sample_lab_pdf


class PlainLabsTestSuite(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_numeric_and_range_parsing_and_evaluation(self) -> None:
        self.assertEqual(parse_numeric_value("13.4"), 13.4)
        self.assertEqual(parse_numeric_value("1,250"), 1250.0)
        self.assertEqual(parse_numeric_value("< 0.5"), 0.5)
        self.assertEqual(parse_numeric_value("≥ 60"), 60.0)
        self.assertIsNone(parse_numeric_value("Negative"))

        low, high, kind = parse_reference_range("12.0 - 16.0")
        self.assertEqual((low, high, kind), (12.0, 16.0, "bounded"))
        self.assertEqual(evaluate_range(13.5, low, high, kind)[0], "in_range")
        self.assertFalse(evaluate_range(13.5, low, high, kind)[1])
        self.assertTrue(evaluate_range(12.1, low, high, kind)[1])  # near_boundary
        self.assertEqual(evaluate_range(10.8, low, high, kind)[0], "below_range")
        self.assertEqual(evaluate_range(17.1, low, high, kind)[0], "above_range")

        # En-dash, "to", reversed bounds
        self.assertEqual(parse_reference_range("70–99"), (70.0, 99.0, "bounded"))
        self.assertEqual(parse_reference_range("70 to 99"), (70.0, 99.0, "bounded"))
        self.assertEqual(parse_reference_range("16.0 - 12.0"), (12.0, 16.0, "bounded"))

        # Exclusive & inclusive upper/lower bounds
        low2, high2, kind2 = parse_reference_range("< 100")
        self.assertEqual((low2, high2, kind2), (None, 100.0, "upper_exclusive"))
        self.assertEqual(evaluate_range(99.0, low2, high2, kind2)[0], "in_range")
        self.assertEqual(evaluate_range(100.0, low2, high2, kind2)[0], "above_range")

        low2i, high2i, kind2i = parse_reference_range("up to 200")
        self.assertEqual((low2i, high2i, kind2i), (None, 200.0, "upper_inclusive"))
        self.assertEqual(evaluate_range(200.0, low2i, high2i, kind2i)[0], "in_range")
        self.assertEqual(evaluate_range(201.0, low2i, high2i, kind2i)[0], "above_range")

        low3, high3, kind3 = parse_reference_range("> 40")
        self.assertEqual((low3, high3, kind3), (40.0, None, "lower_exclusive"))
        self.assertEqual(evaluate_range(38.0, low3, high3, kind3)[0], "below_range")
        self.assertEqual(evaluate_range(55.0, low3, high3, kind3)[0], "in_range")

        low4, high4, kind4 = parse_reference_range("≥ 60")
        self.assertEqual((low4, high4, kind4), (60.0, None, "lower_inclusive"))
        self.assertEqual(evaluate_range(60.0, low4, high4, kind4)[0], "in_range")

        # Qualitative & missing ranges
        self.assertEqual(evaluate_range(None, low, high, kind)[0], "qualitative")
        self.assertEqual(evaluate_range(12.0, None, None, "none")[0], "range_not_provided")

    def test_knowledge_base_lookup_and_safety(self) -> None:
        self.assertEqual(lookup_test("hgb")["canonical_id"], "hemoglobin")
        self.assertEqual(lookup_test("ALT (SGPT)")["canonical_id"], "alt")
        self.assertEqual(lookup_test("Glucose (Fasting)")["canonical_id"], "glucose")
        self.assertEqual(lookup_test("Serum Fasting Glucose Level")["canonical_id"], "glucose")
        self.assertIsNone(lookup_test("ok"))
        self.assertIsNone(lookup_test(""))

        for entry in TESTS_DB:
            for lang in ("en", "es", "hi"):
                self.assertTrue(entry["names"][lang])
                self.assertTrue(entry["measures"][lang])
                self.assertIsInstance(entry["factors"][lang], list)
                combined = entry["measures"][lang] + " " + " ".join(entry["factors"][lang])
                self.assertFalse(contains_unsafe_clinical_advice(combined))

    def test_text_parser_handles_varied_formats_and_dates(self) -> None:
        raw = """
        Patient Name: Demo User
        Collection Date: 2026-11-18
        Hemoglobin        13.4       g/dL       12.0 - 16.0
        Fasting Glucose   106 H      mg/dL      70 - 99
        LDL Cholesterol   138        mg/dL      < 100
        Vitamin B12       340        pg/mL      200 - 900
        Free T4           1.1        ng/dL      0.8 - 1.8
        Platelets | 245 | 10^3/uL | 150 - 400
        Triglycerides\t120\tmg/dL\tup to 150
        Hemoglobin        13.4       g/dL       12.0 - 16.0
        """
        tests, report_date = parse_report_text(raw)
        self.assertEqual(report_date, "2026-11-18")
        names = [t.test_name for t in tests]
        self.assertIn("Hemoglobin", names)
        self.assertEqual(names.count("Hemoglobin"), 1)  # deduplicated
        self.assertIn("Fasting Glucose", names)
        self.assertIn("LDL Cholesterol", names)
        self.assertIn("Vitamin B12", names)
        self.assertIn("Free T4", names)
        self.assertIn("Platelets", names)
        self.assertIn("Triglycerides", names)

        glucose = next(t for t in tests if t.test_name == "Fasting Glucose")
        self.assertEqual(glucose.value, "106")
        self.assertEqual(glucose.unit, "mg/dL")
        self.assertEqual(glucose.reference_range, "70 - 99")
        self.assertEqual(glucose.flag, "H")

        trigs = next(t for t in tests if t.test_name == "Triglycerides")
        self.assertEqual(trigs.reference_range, "<= 150")

    def test_multilingual_analysis_and_safety_guardrails(self) -> None:
        # Positive safety detector check
        self.assertTrue(contains_unsafe_clinical_advice("You have diabetes and should take metformin."))
        self.assertTrue(contains_unsafe_clinical_advice("You can ignore this result, no need to see a doctor."))

        for lang in ("en", "es", "hi"):
            req = AnalyzeRequest(
                report_title="Annual Panel",
                language=lang,
                tests=[
                    LabTestInput(test_name="Hemoglobin", value="13.4", unit="g/dL", reference_range="12.0 - 16.0"),
                    LabTestInput(test_name="LDL Cholesterol", value="148", unit="mg/dL", reference_range="< 100"),
                    LabTestInput(test_name="Ferritin", value="15", unit="ng/mL", reference_range="30 - 300"),
                    LabTestInput(test_name="Custom Biomarker X", value="12", unit="U/L", reference_range=""),
                    LabTestInput(test_name="Qualitative Screen", value="Negative", unit="", reference_range=""),
                ],
            )
            res = analyze_report(req)
            self.assertEqual(res.counts["total"], 5)
            self.assertEqual(res.counts["in_range"], 1)
            self.assertEqual(res.counts["outside_range"], 2)
            self.assertEqual(res.counts["below_range"], 1)
            self.assertEqual(res.counts["above_range"], 1)
            self.assertEqual(res.counts["no_range"], 2)
            self.assertTrue(len(res.disclaimer) > 30)
            self.assertTrue(len(res.doctor_questions) >= 3)

            combined_text = " ".join(
                [res.disclaimer, res.summary_headline, res.summary_details]
                + [r.what_it_measures + " " + r.range_context for r in res.results]
                + [q.question for q in res.doctor_questions]
            )
            self.assertFalse(contains_unsafe_clinical_advice(combined_text))

            # All in-range case
            in_only = analyze_report(
                AnalyzeRequest(
                    language=lang,
                    tests=[LabTestInput(test_name="Hemoglobin", value="13.5", unit="g/dL", reference_range="12.0 - 16.0")],
                )
            )
            self.assertEqual(in_only.counts["outside_range"], 0)
            self.assertGreaterEqual(len(in_only.doctor_questions), 4)

    def test_compare_reports_matches_and_guards_unit_mismatch(self) -> None:
        for lang in ("en", "es", "hi"):
            req = CompareRequest(
                language=lang,
                earlier_label="Aug",
                earlier_date="2026-08-10",
                earlier_tests=[
                    LabTestInput(test_name="LDL Cholesterol", value="148", unit="mg/dL", reference_range="< 100"),
                    LabTestInput(test_name="Glucose", value="108", unit="mg/dL", reference_range="70 - 99"),
                    LabTestInput(test_name="HDL Cholesterol", value="45", unit="mg/dL", reference_range="> 40"),
                    LabTestInput(test_name="Hemoglobin", value="13.4", unit="g/dL", reference_range="12.0 - 16.0"),
                    LabTestInput(test_name="Urine Screen", value="Negative", unit="", reference_range=""),
                    LabTestInput(test_name="Vitamin D", value="22", unit="ng/mL", reference_range="30 - 100"),
                ],
                recent_label="Dec",
                recent_date="2026-12-02",
                recent_tests=[
                    LabTestInput(test_name="LDL", value="122", unit="mg/dL", reference_range="< 100"),
                    LabTestInput(test_name="Fasting Glucose", value="5.5", unit="mmol/L", reference_range="3.9 - 5.5"),
                    LabTestInput(test_name="HDL", value="54", unit="mg/dL", reference_range="> 40"),
                    LabTestInput(test_name="Hgb", value="13.4", unit="g/dL", reference_range="12.0 - 16.0"),
                    LabTestInput(test_name="Urine Screen", value="Negative", unit="", reference_range=""),
                    LabTestInput(test_name="TSH", value="2.1", unit="mIU/L", reference_range="0.4 - 4.5"),
                ],
            )
            comp = compare_reports(req)
            self.assertEqual(comp.matched_count, 5)
            self.assertEqual(comp.unit_mismatch_count, 1)
            self.assertEqual(len(comp.unmatched_earlier), 1)
            self.assertEqual(len(comp.unmatched_recent), 1)

            by_id = {c.canonical_id: c for c in comp.comparisons}
            self.assertEqual(by_id["ldl"].direction, "decreased")
            self.assertEqual(by_id["ldl"].absolute_change, -26.0)
            self.assertEqual(by_id["hdl"].direction, "increased")
            self.assertEqual(by_id["hdl"].absolute_change, 9.0)
            self.assertEqual(by_id["hemoglobin"].direction, "unchanged")
            self.assertEqual(by_id["hemoglobin"].absolute_change, 0.0)
            self.assertEqual(by_id["urine_screen"].direction, "non_numeric")
            self.assertFalse(by_id["glucose"].units_match)
            self.assertEqual(by_id["glucose"].direction, "unit_mismatch")
            self.assertIsNone(by_id["glucose"].absolute_change)

            safety_blob = comp.headline + " " + " ".join(c.trend_summary for c in comp.comparisons) + " " + " ".join(comp.comparison_questions)
            self.assertFalse(contains_unsafe_clinical_advice(safety_blob))

    def test_sample_pdf_roundtrip_and_export_pdf_endpoint(self) -> None:
        for preset in ("routine_blood_panel", "thyroid_energy_panel"):
            dl_resp = self.client.get(f"/api/sample-pdf/{preset}")
            self.assertEqual(dl_resp.status_code, 200)
            self.assertEqual(dl_resp.headers["content-type"], "application/pdf")
            self.assertTrue(dl_resp.content.startswith(b"%PDF-"))

        missing_resp = self.client.get("/api/sample-pdf/nonexistent")
        self.assertEqual(missing_resp.status_code, 404)

        pdf_bytes = generate_sample_lab_pdf("routine_blood_panel")
        b64 = base64.b64encode(pdf_bytes).decode("ascii")
        upload_resp = self.client.post(
            "/api/parse-upload",
            json={"filename": "../../sample_report.pdf", "content_base64": f"data:application/pdf;base64,{b64}"},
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

    def test_upload_multipart_image_and_error_handling(self) -> None:
        # Multipart text upload
        txt_payload = b"Collection Date: 2026-10-01\nHemoglobin 14.1 g/dL 12.0 - 16.0\n"
        mp_resp = self.client.post(
            "/api/parse-upload",
            files={"file": ("lab_notes.txt", txt_payload, "text/plain")},
        )
        self.assertEqual(mp_resp.status_code, 200)
        self.assertEqual(mp_resp.json()["source_type"], "text")
        self.assertEqual(len(mp_resp.json()["tests"]), 1)

        # In-memory PNG image upload -> preview data URL
        img_buf = io.BytesIO()
        Image.new("RGB", (64, 64), color=(240, 248, 255)).save(img_buf, format="PNG")
        img_resp = parse_uploaded_file("scan.png", img_buf.getvalue())
        self.assertEqual(img_resp.source_type, "image")
        self.assertIsNotNone(img_resp.image_data_url)
        self.assertTrue(img_resp.image_data_url.startswith("data:image/jpeg;base64,"))

        # Empty PDF / non-selectable bytes -> graceful empty response
        empty_pdf_resp = parse_uploaded_file("blank.pdf", b"%PDF-1.4\n%%EOF")
        self.assertEqual(empty_pdf_resp.source_type, "pdf")
        self.assertEqual(empty_pdf_resp.extraction_status, "empty")

        # Error cases on /api/parse-upload
        bad_json = self.client.post(
            "/api/parse-upload",
            content=b"{not valid json",
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(bad_json.status_code, 400)

        bad_b64 = self.client.post(
            "/api/parse-upload",
            json={"filename": "a.txt", "content_base64": "!!!not-base64!!!"},
        )
        self.assertEqual(bad_b64.status_code, 400)

        empty_file = self.client.post(
            "/api/parse-upload",
            content=b"",
            headers={"Content-Type": "application/octet-stream", "X-Filename": "a.txt"},
        )
        self.assertEqual(empty_file.status_code, 400)

    def test_home_catalog_parse_text_and_privacy_endpoints(self) -> None:
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("PlainLabs", home.text)
        self.assertEqual(home.headers["x-content-type-options"], "nosniff")
        self.assertEqual(home.headers["x-frame-options"], "DENY")
        self.assertEqual(home.headers["referrer-policy"], "no-referrer")

        for lang in ("en", "es", "hi"):
            cat = self.client.get(f"/api/catalog?language={lang}")
            self.assertEqual(cat.status_code, 200)
            self.assertEqual(cat.headers["cache-control"], "no-store")
            self.assertGreaterEqual(len(cat.json()["tests"]), 25)

        pt_ok = self.client.post("/api/parse-text", json={"text": "TSH  3.2  mIU/L  0.4 - 4.5"})
        self.assertEqual(pt_ok.status_code, 200)
        self.assertEqual(pt_ok.json()["extraction_status"], "parsed")

        pt_empty = self.client.post("/api/parse-text", json={"text": "Hello world without lab numbers"})
        self.assertEqual(pt_empty.status_code, 200)
        self.assertEqual(pt_empty.json()["extraction_status"], "partial")

        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertFalse(health.json()["storage_on_disk"])

        wipe = self.client.post("/api/privacy/wipe-ack")
        self.assertEqual(wipe.status_code, 200)
        self.assertTrue(wipe.json()["wiped"])
        self.assertEqual(wipe.json()["server_retained_records"], 0)

    def test_frontend_i18n_and_accessibility_contracts(self) -> None:
        with open(os.path.join(STATIC_DIR, "index.html"), encoding="utf-8") as fh:
            html_src = fh.read()
        with open(os.path.join(STATIC_DIR, "i18n.js"), encoding="utf-8") as fh:
            i18n_src = fh.read()

        # Verify skip link and ARIA tabpanel pairing
        self.assertIn('href="#main-content"', html_src)
        self.assertIn('id="main-content"', html_src)
        for tab_name in ("input", "results", "compare"):
            self.assertIn(f'aria-controls="panel-{tab_name}"', html_src)
            self.assertIn(f'aria-labelledby="tab-{tab_name}"', html_src)

        # Extract per-language key sets from i18n.js
        lang_blocks = {}
        for lang in ("en", "es", "hi"):
            m = re.search(rf"^\s*{lang}:\s*\{{(.*?)^\s*\}},", i18n_src, re.MULTILINE | re.DOTALL)
            self.assertIsNotNone(m, f"Missing {lang} block in i18n.js")
            keys = set(re.findall(r"^\s*([A-Za-z0-9_]+)\s*:", m.group(1), re.MULTILINE))
            lang_blocks[lang] = keys

        self.assertEqual(lang_blocks["en"], lang_blocks["es"])
        self.assertEqual(lang_blocks["en"], lang_blocks["hi"])

        # Every data-i18n attribute in index.html must exist in UI_STRINGS
        html_i18n_keys = set(re.findall(r'data-i18n="([^"]+)"', html_src))
        missing = html_i18n_keys - lang_blocks["en"]
        self.assertEqual(missing, set(), f"Missing i18n keys: {missing}")


if __name__ == "__main__":
    unittest.main()
