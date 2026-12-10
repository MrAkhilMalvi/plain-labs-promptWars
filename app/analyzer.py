"""Core report evaluation, plain-language explanation, and two-report comparison engine."""

import re
from typing import Dict, List, Optional, Tuple

from app.knowledge_base import (
    CATEGORY_NAMES,
    DISCLAIMERS,
    GLOSSARY,
    STATUS_LABELS,
    lookup_test,
)
from app.models import (
    AnalyzeRequest,
    AnalyzeResponse,
    AnalyzedTestResult,
    CompareRequest,
    CompareResponse,
    ComparisonItem,
    DoctorQuestion,
    GlossaryEntry,
    LabTestInput,
    LanguageCode,
    RangeStatus,
)

# Safety phrases that must NEVER appear in PlainLabs outputs.
PROHIBITED_CLINICAL_PATTERNS = [
    re.compile(r"\byou have\s+(diabetes|cancer|anemia|hypothyroidism|hyperthyroidism|liver disease|kidney disease)\b", re.I),
    re.compile(r"\b(take|start|stop|prescribe|increase|decrease)\s+(metformin|statin|insulin|levothyroxine|medication|dose)\b", re.I),
    re.compile(r"\bignore\s+(this|the)\s+result\b", re.I),
    re.compile(r"\bno need to see a doctor\b", re.I),
]


def parse_numeric_value(raw: str) -> Optional[float]:
    """Extract numeric measurement from a value string like '13.4' or '1,250'."""
    cleaned = raw.strip().replace(",", "")
    m = re.match(r"^[<>≤≥]?\s*(-?\d+(?:\.\d+)?)$", cleaned)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def parse_reference_range(raw: str) -> Tuple[Optional[float], Optional[float], str]:
    """Parse a report-supplied reference range string into (low, high, kind).

    kind is one of: 'bounded', 'upper_exclusive', 'upper_inclusive',
    'lower_exclusive', 'lower_inclusive', 'none'.
    """
    cleaned = (raw or "").strip().replace(",", "")
    if not cleaned:
        return None, None, "none"
    cleaned = cleaned.replace("≤", "<=").replace("≥", ">=")

    # Bounded range: "12.0 - 16.0", "12.0–16.0", "70 to 99"
    m_bound = re.match(
        r"^(-?\d+(?:\.\d+)?)\s*(?:-|–|—|\bto\b)\s*(-?\d+(?:\.\d+)?)$",
        cleaned,
        re.IGNORECASE,
    )
    if m_bound:
        low = float(m_bound.group(1))
        high = float(m_bound.group(2))
        if low <= high:
            return low, high, "bounded"
        return high, low, "bounded"

    # Upper bound: "< 100", "<= 150", "Up to 200"
    m_upper = re.match(r"^(<=|<|up\s+to)\s*(-?\d+(?:\.\d+)?)$", cleaned, re.IGNORECASE)
    if m_upper:
        op = m_upper.group(1).lower()
        val = float(m_upper.group(2))
        kind = "upper_exclusive" if op == "<" else "upper_inclusive"
        return None, val, kind

    # Lower bound: "> 40", ">= 60"
    m_lower = re.match(r"^(>=|>)\s*(-?\d+(?:\.\d+)?)$", cleaned)
    if m_lower:
        op = m_lower.group(1)
        val = float(m_lower.group(2))
        kind = "lower_exclusive" if op == ">" else "lower_inclusive"
        return val, None, kind

    return None, None, "none"


def evaluate_range(
    value: Optional[float],
    low: Optional[float],
    high: Optional[float],
    kind: str,
) -> Tuple[RangeStatus, bool, Optional[float], Optional[float], Optional[float]]:
    """Evaluate a numeric value against a parsed reference range and compute visual gauge coordinates."""
    if value is None:
        return "qualitative", False, None, None, None
    if kind == "none":
        return "range_not_provided", False, None, None, None

    status: RangeStatus = "in_range"
    near_boundary = False

    if kind == "bounded" and low is not None and high is not None:
        if value < low:
            status = "below_range"
        elif value > high:
            status = "above_range"
        span = max(high - low, 1e-6)
        if status == "in_range" and (value - low <= 0.08 * span or high - value <= 0.08 * span):
            near_boundary = True
        # Visual window extends 35% below low and 35% above high
        pad = max(span * 0.4, abs(high) * 0.12, 1e-3)
        vis_min = low - pad
        vis_max = high + pad
        if value < vis_min:
            vis_min = value - pad * 0.25
        if value > vis_max:
            vis_max = value + pad * 0.25
        total_span = max(vis_max - vis_min, 1e-6)
        r_start = round((low - vis_min) / total_span * 100, 1)
        r_end = round((high - vis_min) / total_span * 100, 1)
        g_pct = round(max(3.0, min(97.0, (value - vis_min) / total_span * 100)), 1)
        return status, near_boundary, g_pct, r_start, r_end

    if kind in ("upper_exclusive", "upper_inclusive") and high is not None:
        is_above = value >= high if kind == "upper_exclusive" else value > high
        status = "above_range" if is_above else "in_range"
        if not is_above and high > 0 and value >= high * 0.92:
            near_boundary = True
        vis_min = min(0.0, value * 0.9)
        vis_max = max(high * 1.45, value * 1.15, 1.0)
        total_span = max(vis_max - vis_min, 1e-6)
        r_start = round((0.0 - vis_min) / total_span * 100, 1)
        r_end = round((high - vis_min) / total_span * 100, 1)
        g_pct = round(max(3.0, min(97.0, (value - vis_min) / total_span * 100)), 1)
        return status, near_boundary, g_pct, r_start, r_end

    if kind in ("lower_exclusive", "lower_inclusive") and low is not None:
        is_below = value <= low if kind == "lower_exclusive" else value < low
        status = "below_range" if is_below else "in_range"
        if not is_below and low > 0 and value <= low * 1.08:
            near_boundary = True
        vis_min = min(0.0, low * 0.35, value * 0.8)
        vis_max = max(low * 1.75, value * 1.15, 1.0)
        total_span = max(vis_max - vis_min, 1e-6)
        r_start = round((low - vis_min) / total_span * 100, 1)
        r_end = 100.0
        g_pct = round(max(3.0, min(97.0, (value - vis_min) / total_span * 100)), 1)
        return status, near_boundary, g_pct, r_start, r_end

    return "range_not_provided", False, None, None, None


def _build_range_context(
    lang: LanguageCode,
    display_name: str,
    value_raw: str,
    unit: str,
    ref_raw: str,
    status: RangeStatus,
    near_boundary: bool,
) -> str:
    val_disp = f"{value_raw} {unit}".strip()
    if lang == "es":
        if status == "in_range":
            base = f"Su valor ({val_disp}) se encuentra dentro del rango de referencia indicado en el informe ({ref_raw})."
            if near_boundary:
                base += " Está cerca del borde del rango, por lo que su médico lo interpretará junto con sus antecedentes."
            return base
        if status == "below_range":
            return (
                f"Su valor ({val_disp}) está por debajo del rango de referencia indicado en el informe ({ref_raw}). "
                "Un valor fuera de rango no es un diagnóstico por sí solo; conviene comentarlo con un profesional de la salud."
            )
        if status == "above_range":
            return (
                f"Su valor ({val_disp}) está por encima del rango de referencia indicado en el informe ({ref_raw}). "
                "Un valor fuera de rango no es un diagnóstico por sí solo; conviene comentarlo con un profesional de la salud."
            )
        if status == "range_not_provided":
            return (
                f"Su resultado registrado es {val_disp}. No se proporcionó un rango de referencia en el informe para compararlo; "
                "los rangos varían según el laboratorio."
            )
        return f"Resultado informado para {display_name}: {val_disp}. Consulte con su médico cómo se aplica a su caso."

    if lang == "hi":
        if status == "in_range":
            base = f"आपका मान ({val_disp}) आपकी रिपोर्ट में दी गई संदर्भ सीमा ({ref_raw}) के भीतर है।"
            if near_boundary:
                base += " यह सीमा के किनारे के करीब है, इसलिए डॉक्टर इसे आपकी पूरी सेहत के साथ देखेंगे।"
            return base
        if status == "below_range":
            return (
                f"आपका मान ({val_disp}) रिपोर्ट की संदर्भ सीमा ({ref_raw}) से कम है। "
                "सीमा से बाहर का मान अपने आप कोई निदान नहीं है; कृपया योग्य डॉक्टर से इस पर चर्चा करें।"
            )
        if status == "above_range":
            return (
                f"आपका मान ({val_disp}) रिपोर्ट की संदर्भ सीमा ({ref_raw}) से अधिक है। "
                "सीमा से बाहर का मान अपने आप कोई निदान नहीं है; कृपया योग्य डॉक्टर से इस पर चर्चा करें।"
            )
        if status == "range_not_provided":
            return (
                f"आपका दर्ज परिणाम {val_disp} है। तुलना के लिए संदर्भ सीमा नहीं दी गई है; "
                "प्रत्येक लैब की सीमा थोड़ी अलग हो सकती है।"
            )
        return f"{display_name} का परिणाम: {val_disp}। इसके अर्थ के लिए अपने डॉक्टर से बात करें।"

    # English default
    if status == "in_range":
        base = f"Your result ({val_disp}) falls inside the reference range listed on your report ({ref_raw})."
        if near_boundary:
            base += " Because it sits near the edge of that range, your clinician will look at it alongside your overall health picture."
        return base
    if status == "below_range":
        return (
            f"Your result ({val_disp}) is below the reference range listed on your report ({ref_raw}). "
            "A number outside the reference range is not a diagnosis by itself—please review it with a qualified healthcare professional."
        )
    if status == "above_range":
        return (
            f"Your result ({val_disp}) is above the reference range listed on your report ({ref_raw}). "
            "A number outside the reference range is not a diagnosis by itself—please review it with a qualified healthcare professional."
        )
    if status == "range_not_provided":
        return (
            f"Your entered result is {val_disp}. No reference range was provided on this row, and healthy ranges can vary slightly by laboratory."
        )
    return f"Reported result for {display_name}: {val_disp}. Ask your clinician how this applies to your health context."


def _build_test_questions(
    lang: LanguageCode,
    display_name: str,
    value_raw: str,
    unit: str,
    ref_raw: str,
    status: RangeStatus,
) -> List[str]:
    val_disp = f"{value_raw} {unit}".strip()
    if lang == "es":
        if status in ("above_range", "below_range"):
            direction = "por encima" if status == "above_range" else "por debajo"
            return [
                f"Mi {display_name} fue {val_disp} ({direction} del rango de referencia {ref_raw}). ¿Qué significa esto en el contexto de mi salud general?",
                f"¿Pudieron influir factores como el ayuno, la hidratación o medicamentos actuales en mi resultado de {display_name}?",
                f"¿Recomienda repetir la prueba de {display_name} más adelante para observar una tendencia?",
            ]
        return [
            f"¿Mi resultado de {display_name} ({val_disp}) es adecuado para mi edad e historial médico?",
        ]

    if lang == "hi":
        if status in ("above_range", "below_range"):
            direction = "अधिक" if status == "above_range" else "कम"
            return [
                f"मेरा {display_name} {val_disp} आया है (रिपोर्ट की सीमा {ref_raw} से {direction})। मेरी समग्र सेहत के संदर्भ में इसका क्या महत्व है?",
                f"क्या खाली पेट रहना, पानी की मात्रा या मेरी वर्तमान दवाइयां {display_name} के मान को प्रभावित कर सकती हैं?",
                f"क्या हमें कुछ समय बाद {display_name} की दोबारा जांच करवानी चाहिए?",
            ]
        return [
            f"क्या मेरी उम्र और स्वास्थ्य स्थिति के अनुसार {display_name} ({val_disp}) का यह मान संतोषजनक है?",
        ]

    # English
    if status in ("above_range", "below_range"):
        direction = "above" if status == "above_range" else "below"
        return [
            f"My {display_name} was {val_disp} ({direction} the report's reference range of {ref_raw}). How should we interpret this in the context of my overall health?",
            f"Could everyday factors like fasting, hydration, recent activity, or current medications or supplements affect my {display_name} result?",
            f"Would it make sense to recheck {display_name} at a follow-up visit to track how it changes over time?",
        ]
    if status == "range_not_provided":
        return [
            f"My report lists {display_name} as {val_disp} without a reference range—what range does your practice typically look for?",
        ]
    return [
        f"Does my {display_name} result ({val_disp}) look steady and appropriate for my age and health history?",
    ]


def _generic_explanation(lang: LanguageCode, test_name: str) -> str:
    if lang == "es":
        return (
            f"{test_name} es una medición de laboratorio específica de su informe. "
            "Su equipo médico puede explicarle exactamente qué evalúa en su caso particular."
        )
    if lang == "hi":
        return (
            f"{test_name} आपकी रिपोर्ट की एक विशिष्ट लैब जांच है। "
            "आपकी व्यक्तिगत स्थिति में यह क्या दर्शाती है, इसके लिए अपने डॉक्टर से पूछें।"
        )
    return (
        f"{test_name} is a specific laboratory measurement included on your report. "
        "Ask your clinician or ordering provider to walk through how it fits into your panel."
    )


def _build_summary(
    lang: LanguageCode,
    total: int,
    in_range: int,
    outside_names: List[str],
    no_range_count: int,
) -> Tuple[str, str]:
    outside_count = len(outside_names)
    if lang == "es":
        if outside_count == 0 and no_range_count == 0:
            headline = f"Los {total} valores analizados están dentro del rango de referencia de su informe."
            details = "Todos los resultados ingresados se encuentran dentro de los rangos suministrados por el laboratorio. Lleve una copia a su profesional de salud para revisarlos según sus síntomas y antecedentes."
        elif outside_count > 0:
            joined = ", ".join(outside_names[:4]) + (" y otros" if outside_count > 4 else "")
            headline = f"{in_range} de {total} pruebas están dentro del rango; {outside_count} están fuera del rango del informe."
            details = f"Los resultados fuera del rango indicado ({joined}) son buenos puntos para conversar en su próxima consulta. Recuerde que un número fuera de rango por sí solo no es un diagnóstico."
        else:
            headline = f"Se organizaron {total} resultados de laboratorio ({in_range} dentro del rango)."
            details = f"{no_range_count} prueba(s) no tenían rango de referencia en los datos ingresados; su médico podrá indicar los valores esperados."
        return headline, details

    if lang == "hi":
        if outside_count == 0 and no_range_count == 0:
            headline = f"सभी {total} जांचे गए मान आपकी रिपोर्ट की संदर्भ सीमा के भीतर हैं।"
            details = "दर्ज किए गए सभी परिणाम लैब की सामान्य सीमा में हैं। अपनी समग्र सेहत और लक्षणों के आधार पर डॉक्टर से इनकी समीक्षा अवश्य करें।"
        elif outside_count > 0:
            joined = ", ".join(outside_names[:4]) + (" और अन्य" if outside_count > 4 else "")
            headline = f"{total} में से {in_range} जांचें सामान्य सीमा में हैं; {outside_count} संदर्भ सीमा से बाहर हैं।"
            details = f"संदर्भ सीमा से बाहर के मान ({joined}) डॉक्टर के साथ चर्चा करने के लिए महत्वपूर्ण बिंदु हैं। ध्यान रखें कि केवल एक संख्या से किसी बीमारी का निदान नहीं होता।"
        else:
            headline = f"कुल {total} लैब परिणाम व्यवस्थित किए गए ({in_range} सामान्य सीमा के भीतर)।"
            details = f"{no_range_count} जांच में संदर्भ सीमा दर्ज नहीं थी; आपके डॉक्टर इसके लिए सही सीमा बता सकते हैं।"
        return headline, details

    # English
    if outside_count == 0 and no_range_count == 0:
        headline = f"All {total} measured tests are inside the report's reference ranges."
        details = (
            "Every test with a listed reference range fell within the expected span on your report. "
            "It is still helpful to review these numbers with your healthcare professional alongside how you are feeling."
        )
    elif outside_count > 0:
        joined = ", ".join(outside_names[:4]) + (f", and {outside_count - 4} more" if outside_count > 4 else "")
        headline = f"{in_range} of {total} tests are inside range; {outside_count} sit outside the report's reference range."
        details = (
            f"The value(s) outside the listed range—{joined}—are helpful priorities to discuss at your next appointment. "
            "Being outside a lab's reference range does not by itself diagnose a condition."
        )
    else:
        headline = f"Organized {total} lab results ({in_range} inside reference range)."
        details = (
            f"{no_range_count} test(s) did not include a reference range. "
            "Your healthcare professional can clarify the expected range for your lab and health history."
        )
    return headline, details


def _general_appointment_questions(lang: LanguageCode) -> List[DoctorQuestion]:
    if lang == "es":
        return [
            DoctorQuestion(
                id="gen-1",
                category="Contexto general",
                question="Viendo todos estos resultados en conjunto, ¿cuál es la conclusión general para mi salud?",
                priority="standard",
            ),
            DoctorQuestion(
                id="gen-2",
                category="Contexto general",
                question="¿Alguno de mis medicamentos actuales, vitaminas o alimentos antes del examen pudo influir en estas cifras?",
                priority="standard",
            ),
            DoctorQuestion(
                id="gen-3",
                category="Seguimiento",
                question="¿Cuándo sugiere repetir estos análisis y qué cambios deberíamos observar con el tiempo?",
                priority="standard",
            ),
        ]
    if lang == "hi":
        return [
            DoctorQuestion(
                id="gen-1",
                category="समग्र जानकारी",
                question="इन सभी रिपोर्ट परिणामों को एक साथ देखने पर मेरी सेहत की समग्र स्थिति कैसी है?",
                priority="standard",
            ),
            DoctorQuestion(
                id="gen-2",
                category="समग्र जानकारी",
                question="क्या मेरी वर्तमान दवाइयां, सप्लीमेंट या जांच से पहले का खान-पान इन मानों को प्रभावित कर सकता है?",
                priority="standard",
            ),
            DoctorQuestion(
                id="gen-3",
                category="आगे की जांच",
                question="मुझे अगली बार ये जांचें कब करवानी चाहिए और किन बदलावों पर ध्यान देना चाहिए?",
                priority="standard",
            ),
        ]
    return [
        DoctorQuestion(
            id="gen-1",
            category="Overall Picture",
            question="Looking at all of these results together alongside my symptoms and health history, what is the big-picture takeaway?",
            priority="standard",
        ),
        DoctorQuestion(
            id="gen-2",
            category="Overall Picture",
            question="Could any of my current medications, over-the-counter supplements, or fasting/hydration timing have affected these numbers?",
            priority="standard",
        ),
        DoctorQuestion(
            id="gen-3",
            category="Next Steps",
            question="When do you recommend repeating any of these tests, and are there specific trends we should watch over time?",
            priority="standard",
        ),
    ]


def analyze_report(req: AnalyzeRequest) -> AnalyzeResponse:
    """Analyze and explain a list of manually entered or parsed lab tests."""
    lang = req.language
    analyzed_results: List[AnalyzedTestResult] = []
    doctor_questions: List[DoctorQuestion] = []
    outside_names: List[str] = []
    in_range_count = 0
    below_count = 0
    above_count = 0
    no_range_count = 0

    for idx, item in enumerate(req.tests):
        kb_entry = lookup_test(item.test_name)
        canonical_id = kb_entry["canonical_id"] if kb_entry else None
        cat_key = kb_entry["category"] if kb_entry else "other"
        category_label = CATEGORY_NAMES[cat_key][lang]
        display_name = kb_entry["names"][lang] if kb_entry else item.test_name.strip()

        num_val = parse_numeric_value(item.value)
        low, high, kind = parse_reference_range(item.reference_range)
        status, near_boundary, g_pct, r_start, r_end = evaluate_range(num_val, low, high, kind)

        if status == "in_range":
            in_range_count += 1
        elif status == "below_range":
            below_count += 1
            outside_names.append(display_name)
        elif status == "above_range":
            above_count += 1
            outside_names.append(display_name)
        elif status in ("range_not_provided", "qualitative"):
            no_range_count += 1

        what_it_measures = kb_entry["measures"][lang] if kb_entry else _generic_explanation(lang, display_name)
        factors = kb_entry["factors"][lang] if kb_entry else []
        range_context = _build_range_context(
            lang, display_name, item.value.strip(), item.unit.strip(), item.reference_range.strip(), status, near_boundary
        )
        per_test_questions = _build_test_questions(
            lang, display_name, item.value.strip(), item.unit.strip(), item.reference_range.strip(), status
        )

        result_obj = AnalyzedTestResult(
            id=f"test-{idx + 1}",
            canonical_id=canonical_id,
            test_name=item.test_name.strip(),
            display_name=display_name,
            category=category_label,
            value_raw=item.value.strip(),
            numeric_value=num_val,
            unit=item.unit.strip(),
            reference_range_raw=item.reference_range.strip(),
            range_low=low,
            range_high=high,
            status=status,
            status_label=STATUS_LABELS[status][lang],
            near_boundary=near_boundary,
            gauge_percent=g_pct,
            range_start_percent=r_start,
            range_end_percent=r_end,
            what_it_measures=what_it_measures,
            range_context=range_context,
            common_non_diagnostic_factors=factors,
            questions=per_test_questions,
            matched_known_test=kb_entry is not None,
        )
        analyzed_results.append(result_obj)

        # Promote outside-range test questions to high priority
        if status in ("below_range", "above_range"):
            for q_idx, q_text in enumerate(per_test_questions[:2]):
                doctor_questions.append(
                    DoctorQuestion(
                        id=f"q-{idx + 1}-{q_idx + 1}",
                        category=category_label,
                        related_test=display_name,
                        question=q_text,
                        priority="high",
                    )
                )

    # Add general context questions + up to 2 routine in-range questions if no outside values exist
    if not doctor_questions and analyzed_results:
        first_res = analyzed_results[0]
        if first_res.questions:
            doctor_questions.append(
                DoctorQuestion(
                    id="q-routine-1",
                    category=first_res.category,
                    related_test=first_res.display_name,
                    question=first_res.questions[0],
                    priority="standard",
                )
            )
    doctor_questions.extend(_general_appointment_questions(lang))

    headline, details = _build_summary(lang, len(analyzed_results), in_range_count, outside_names, no_range_count)
    glossary_entries = [
        GlossaryEntry(term=g["term"][lang], definition=g["definition"][lang]) for g in GLOSSARY
    ]

    return AnalyzeResponse(
        report_title=(req.report_title or "Lab Report").strip(),
        report_date=req.report_date,
        language=lang,
        disclaimer=DISCLAIMERS[lang],
        summary_headline=headline,
        summary_details=details,
        counts={
            "total": len(analyzed_results),
            "in_range": in_range_count,
            "outside_range": below_count + above_count,
            "below_range": below_count,
            "above_range": above_count,
            "no_range": no_range_count,
        },
        results=analyzed_results,
        doctor_questions=doctor_questions,
        glossary=glossary_entries,
    )


def _normalize_unit(unit: str) -> str:
    return (
        (unit or "")
        .strip()
        .lower()
        .replace("µ", "u")
        .replace("μ", "u")
        .replace(" ", "")
    )


def _match_key(item: LabTestInput) -> Tuple[str, str, str]:
    kb = lookup_test(item.test_name)
    if kb:
        return kb["canonical_id"], kb["category"], kb["names"]["en"]
    norm = re.sub(r"[^a-z0-9]+", "_", item.test_name.lower()).strip("_")
    return norm or item.test_name.lower(), "other", item.test_name.strip()


def compare_reports(req: CompareRequest) -> CompareResponse:
    """Compare two dated lab reports when test names and units match."""
    lang = req.language

    earlier_map: Dict[str, Tuple[LabTestInput, str, str]] = {}
    for item in req.earlier_tests:
        key, cat_key, _ = _match_key(item)
        earlier_map[key] = (item, cat_key, item.test_name.strip())

    recent_map: Dict[str, Tuple[LabTestInput, str, str]] = {}
    for item in req.recent_tests:
        key, cat_key, _ = _match_key(item)
        recent_map[key] = (item, cat_key, item.test_name.strip())

    comparisons: List[ComparisonItem] = []
    comparison_questions: List[str] = []
    unit_mismatch_count = 0

    for key, (r_item, cat_key, r_raw_name) in recent_map.items():
        if key not in earlier_map:
            continue
        e_item, _, _ = earlier_map[key]
        kb = lookup_test(r_item.test_name) or lookup_test(e_item.test_name)
        display_name = kb["names"][lang] if kb else r_raw_name
        category_label = CATEGORY_NAMES[cat_key][lang]

        e_unit = e_item.unit.strip()
        r_unit = r_item.unit.strip()
        units_match = _normalize_unit(e_unit) == _normalize_unit(r_unit)

        e_num = parse_numeric_value(e_item.value)
        r_num = parse_numeric_value(r_item.value)

        ref_used = r_item.reference_range.strip() or e_item.reference_range.strip()
        e_low, e_high, e_kind = parse_reference_range(e_item.reference_range.strip() or ref_used)
        r_low, r_high, r_kind = parse_reference_range(r_item.reference_range.strip() or ref_used)

        e_status, *_ = evaluate_range(e_num, e_low, e_high, e_kind)
        r_status, *_ = evaluate_range(r_num, r_low, r_high, r_kind)

        abs_change: Optional[float] = None
        pct_change: Optional[float] = None
        question: Optional[str] = None

        if not units_match:
            unit_mismatch_count += 1
            direction = "unit_mismatch"
            if lang == "es":
                trend_summary = (
                    f"Las unidades difieren ({e_unit or 'sin unidad'} vs. {r_unit or 'sin unidad'}). "
                    "No se calcula un cambio numérico directo para evitar comparaciones incorrectas."
                )
                question = f"Mi prueba de {display_name} aparece en unidades distintas ({e_unit} y {r_unit}). ¿Cómo podemos compararlas de forma precisa?"
            elif lang == "hi":
                trend_summary = (
                    f"दोनों रिपोर्ट में इकाइयां (units) अलग हैं ({e_unit or 'नहीं दी'} बनाम {r_unit or 'नहीं दी'})। "
                    "गलत तुलना से बचने के लिए सीधा अंतर नहीं निकाला गया है।"
                )
                question = f"दोनों रिपोर्ट में {display_name} की इकाइयां अलग हैं ({e_unit} और {r_unit})—इन्हें सही तरीके से कैसे तुलना करें?"
            else:
                trend_summary = (
                    f"Units differ between reports ({e_unit or 'none'} vs. {r_unit or 'none'}). "
                    "Direct numeric subtraction is skipped so incompatible scales are not mixed."
                )
                question = f"My {display_name} reports used different units ({e_unit or 'unspecified'} vs. {r_unit or 'unspecified'}). Can we convert and compare these two dates together?"
        elif e_num is None or r_num is None:
            direction = "non_numeric"
            trend_summary = f"Reported as '{e_item.value}' then '{r_item.value}'."
        else:
            abs_change = round(r_num - e_num, 3)
            pct_change = round((abs_change / e_num) * 100, 1) if e_num != 0 else None
            if abs_change > 0:
                direction = "increased"
            elif abs_change < 0:
                direction = "decreased"
            else:
                direction = "unchanged"

            sign = "+" if abs_change > 0 else ""
            pct_txt = f" ({sign}{pct_change}%)" if pct_change is not None else ""
            if lang == "es":
                trend_summary = f"Cambió de {e_item.value} a {r_item.value} {r_unit} ({sign}{abs_change:g}{pct_txt})."
                if r_status in ("above_range", "below_range") or e_status != r_status:
                    question = f"Mi {display_name} cambió de {e_item.value} a {r_item.value} {r_unit} entre estas fechas. ¿Este cambio es significativo para mí?"
            elif lang == "hi":
                trend_summary = f"{e_item.value} से बदलकर {r_item.value} {r_unit} हुआ ({sign}{abs_change:g}{pct_txt})।"
                if r_status in ("above_range", "below_range") or e_status != r_status:
                    question = f"मेरा {display_name} इन दो तारीखों के बीच {e_item.value} से {r_item.value} {r_unit} हो गया। क्या यह बदलाव महत्वपूर्ण है?"
            else:
                trend_summary = f"Moved from {e_item.value} to {r_item.value} {r_unit} ({sign}{abs_change:g} {r_unit}{pct_txt})."
                if r_status in ("above_range", "below_range") or e_status != r_status:
                    question = f"My {display_name} moved from {e_item.value} to {r_item.value} {r_unit} between {req.earlier_date or req.earlier_label} and {req.recent_date or req.recent_label}. Is this shift clinically meaningful?"

        if question:
            comparison_questions.append(question)

        comparisons.append(
            ComparisonItem(
                canonical_id=key,
                display_name=display_name,
                category=category_label,
                unit_earlier=e_unit,
                unit_recent=r_unit,
                units_match=units_match,
                earlier_value_raw=e_item.value.strip(),
                recent_value_raw=r_item.value.strip(),
                earlier_numeric=e_num,
                recent_numeric=r_num,
                earlier_status=e_status,
                recent_status=r_status,
                earlier_status_label=STATUS_LABELS[e_status][lang],
                recent_status_label=STATUS_LABELS[r_status][lang],
                reference_range_used=ref_used,
                absolute_change=abs_change,
                percent_change=pct_change,
                direction=direction,
                trend_summary=trend_summary,
                question=question,
            )
        )

    unmatched_earlier = [
        e_item.test_name.strip() for k, (e_item, _, _) in earlier_map.items() if k not in recent_map
    ]
    unmatched_recent = [
        r_item.test_name.strip() for k, (r_item, _, _) in recent_map.items() if k not in earlier_map
    ]

    matched_count = len(comparisons)
    if lang == "es":
        headline = f"Se compararon {matched_count} pruebas coincidentes entre ambos informes."
    elif lang == "hi":
        headline = f"दोनों रिपोर्ट के बीच {matched_count} मिलती-जुलती जांचों की तुलना की गई।"
    else:
        headline = f"Compared {matched_count} matching test(s) across your two reports."

    return CompareResponse(
        language=lang,
        disclaimer=DISCLAIMERS[lang],
        earlier_label=req.earlier_label,
        earlier_date=req.earlier_date,
        recent_label=req.recent_label,
        recent_date=req.recent_date,
        headline=headline,
        matched_count=matched_count,
        unit_mismatch_count=unit_mismatch_count,
        unmatched_earlier=unmatched_earlier,
        unmatched_recent=unmatched_recent,
        comparisons=comparisons,
        comparison_questions=comparison_questions,
    )


def contains_unsafe_clinical_advice(text: str) -> bool:
    """Return True if text violates PlainLabs non-diagnostic safety rules."""
    return any(pattern.search(text) for pattern in PROHIBITED_CLINICAL_PATTERNS)
