# PlainLabs — Patient-Friendly Lab Report Explainer

PlainLabs turns uploaded or manually entered laboratory reports into clear, structured, plain-language explanations and neutral appointment questions—without diagnosing, prescribing, or storing personal health data.

## Key Features

### Core Requirements
1. **Flexible Report Input**
   - **PDF, Image, & Text Upload**: Ephemeral parsing of PDF reports (`pdftotext -layout`), pasted patient-portal text, or uploaded images (automatic OCR when Tesseract is installed, or a **side-by-side zoomed image transcription workspace** when OCR is unavailable).
   - **Manual Structured Entry**: Enter or edit `Test Name`, `Result`, `Unit`, and `Reference Range` with smart biomarker autocomplete.
   - **Downloadable Synthetic Sample PDFs & 1-Click Presets**: Test real PDF extraction immediately.
2. **Plain-Language Explanations**
   - Covers 30+ common blood, lipid, metabolic, kidney, liver, thyroid, vitamin, and iron tests with everyday descriptions of what each test generally measures, common non-diagnostic influences, and an accessible medical glossary.
3. **Readable Result Summary**
   - Concise executive summary, counts (`Inside Range`, `Outside Range`), visual range-position bars, and accessible status badges (`✓ Inside Reference Range`, `↑ Above Reference Range`, `↓ Below Reference Range`) strictly evaluated against the report-supplied reference range.
4. **Neutral Questions for the Doctor**
   - Tailored, non-diagnostic appointment questions prioritized around outside-range findings, interactive checklist, custom question input, and personal visit notes.
5. **Privacy & Data Deletion Controls**
   - **Zero Server Persistence**: Uploaded files are processed in memory / self-deleting temporary directories and never saved to disk or any database.
   - **Instant Wipe**: One-click **Delete All Data** in the header and Privacy modal clears all session state, uploaded previews, notes, and browser storage.

### Optional Enhancements Implemented
- **Multilingual Support + Text-to-Speech (TTS)**: Full UI, explanations, glossary, and doctor questions in **English**, **Español**, and **हिन्दी**, plus browser Web Speech API read-aloud with speed control (`0.85x`, `1.0x`, `1.15x`).
- **Two-Date Report Comparison**: Side-by-side comparison across two dated reports with canonical test matching, unit-compatibility verification (refuses incompatible subtraction), deltas, and trend questions.
- **Clinician & Caregiver Export**: Generates a formatted, print-ready **PDF Handout** (`/api/export-pdf`), browser Print view, and one-click plain-text copy.

## Safety Guardrails
- Prominent medical disclaimer on every view and exported PDF.
- PlainLabs never diagnoses diseases, recommends treatments/medications, or advises ignoring any result.
- Automated safety test suite verifies prohibited diagnostic/prescriptive language never appears in outputs.

## Running Locally

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` in your browser.

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```
