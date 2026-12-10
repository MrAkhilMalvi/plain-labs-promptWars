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
PROHIBITED_CLINICAL_PATTERNS = (
    re.compile(r"\byou have\s+(diabetes|cancer|anemia|hypothyroidism|hyperthyroidism|liver disease|kidney disease)\b", re.I),
    re.compile(r"\b(take|start|stop|prescribe|increase|decrease)\s+(metformin|statin|insulin|levothyroxine|medication|dose)\b", re.I),
    re.compile(r"\bignore\s+(this|the)\s+result\b", re.I),
    re.compile(r"\bno need to see a doctor\b", re.I),
)

_NUMERIC_VALUE_RE = re.compile(r"^[<>≤≥]?\s*(-?\d+(?:\.\d+)?)$")
_BOUNDED_RANGE_RE = re.compile(r"^(-?\d+(?:\.\d+)?)\s*(?:-|–|—|\bto\b)\s*(-?\d+(?:\.\d+)?)$", re.IGNORECASE)
_UPPER_RANGE_RE = re.compile(r"^(<=|<|up\s+to)\s*(-?\d+(?:\.\d+)?)$", re.IGNORECASE)
_LOWER_RANGE_RE = re.compile(r"^(>=|>)\s*(-?\d+(?:\.\d+)?)$")
_SLUG_RE = re.compile(r"[^a-z0-9]+")

_GLOSSARY_BY_LANG: Dict[str, List[GlossaryEntry]] = {
    lang: [GlossaryEntry(term=g["term"][lang], definition=g["definition"][lang]) for g in GLOSSARY]
    for lang in ("en", "es", "hi")
}

_RANGE_CONTEXT_TEMPLATES: Dict[str, Dict[RangeStatus, str]] = {
    "en": {
        "in_range": "Your result ({val}) falls inside the reference range listed on your report ({ref}).",
        "below_range": (
            "Your result ({val}) is below the reference range listed on your report ({ref}). "
            "A number outside the reference range is not a diagnosis by itself—please review it with a qualified healthcare professional."
        ),
        "above_range": (
            "Your result ({val}) is above the reference range listed on your report ({ref}). "
            "A number outside the reference range is not a diagnosis by itself—please review it with a qualified healthcare professional."
        ),
        "range_not_provided": (
            "Your entered result is {val}. No reference range was provided on this row, "
            "and healthy ranges can vary slightly by laboratory."
        ),
        "qualitative": "Reported result for {name}: {val}. Ask your clinician how this applies to your health context.",
    },
    "es": {
        "in_range": "Su valor ({val}) se encuentra dentro del rango de referencia indicado en el informe ({ref}).",
        "below_range": (
            "Su valor ({val}) está por debajo del rango de referencia indicado en el informe ({ref}). "
            "Un valor fuera de rango no es un diagnóstico por sí solo; conviene comentarlo con un profesional de la salud."
        ),
        "above_range": (
            "Su valor ({val}) está por encima del rango de referencia indicado en el informe ({ref}). "
            "Un valor fuera de rango no es un diagnóstico por sí solo; conviene comentarlo con un profesional de la salud."
        ),
        "range_not_provided": (
            "Su resultado registrado es {val}. No se proporcionó un rango de referencia en el informe para compararlo; "
            "los rangos varían según el laboratorio."
        ),
        "qualitative": "Resultado informado para {name}: {val}. Consulte con su médico cómo se aplica a su caso.",
    },
    "hi": {
        "in_range": "आपका मान ({val}) आपकी रिपोर्ट में दी गई संदर्भ सीमा ({ref}) के भीतर है।",
        "below_range": (
            "आपका मान ({val}) रिपोर्ट की संदर्भ सीमा ({ref}) से कम है। "
            "सीमा से बाहर का मान अपने आप कोई निदान नहीं है; कृपया योग्य डॉक्टर से इस पर चर्चा करें।"
        ),
        "above_range": (
            "आपका मान ({val}) रिपोर्ट की संदर्भ सीमा ({ref}) से अधिक है। "
            "सीमा से बाहर का मान अपने आप कोई निदान नहीं है; कृपया योग्य डॉक्टर से इस पर चर्चा करें।"
        ),
        "range_not_provided": (
            "आपका दर्ज परिणाम {val} है। तुलना के लिए संदर्भ सीमा नहीं दी गई है; "
            "प्रत्येक लैब की सीमा थोड़ी अलग हो सकती है।"
        ),
        "qualitative": "{name} का परिणाम: {val}। इसके अर्थ के लिए अपने डॉक्टर से बात करें।",
    },
}

_NEAR_BOUNDARY_NOTES: Dict[str, str] = {
    "en": " Because it sits near the edge of that range, your clinician will look at it alongside your overall health picture.",
    "es": " Está cerca del borde del rango, por lo que su médico lo interpretará junto con sus antecedentes.",
    "hi": " यह सीमा के किनारे के करीब है, इसलिए डॉक्टर इसे आपकी पूरी सेहत के साथ देखेंगे।",
}

_DIRECTION_LABELS: Dict[str, Dict[str, str]] = {
    "en": {"above_range": "above", "below_range": "below"},
    "es": {"above_range": "por encima", "below_range": "por debajo"},
    "hi": {"above_range": "अधिक", "below_range": "कम"},
}

_OUTSIDE_QUESTION_TEMPLATES: Dict[str, Tuple[str, ...]] = {
    "en": (
        "My {name} was {val} ({dir} the report's reference range of {ref}). How should we interpret this in the context of my overall health?",
        "Could everyday factors like fasting, hydration, recent activity, or current medications or supplements affect my {name} result?",
        "Would it make sense to recheck {name} at a follow-up visit to track how it changes over time?",
    ),
    "es": (
        "Mi {name} fue {val} ({dir} del rango de referencia {ref}). ¿Qué significa esto en el contexto de mi salud general?",
        "¿Pudieron influir factores como el ayuno, la hidratación o medicamentos actuales en mi resultado de {name}?",
        "¿Recomienda repetir la prueba de {name} más adelante para observar una tendencia?",
    ),
    "hi": (
        "मेरा {name} {val} आया है (रिपोर्ट की सीमा {ref} से {dir})। मेरी समग्र सेहत के संदर्भ में इसका क्या महत्व है?",
        "क्या खाली पेट रहना, पानी की मात्रा या मेरी वर्तमान दवाइयां {name} के मान को प्रभावित कर सकती हैं?",
        "क्या हमें कुछ समय बाद {name} की दोबारा जांच करवानी चाहिए?",
    ),
}

_ROUTINE_QUESTION_TEMPLATES: Dict[str, Dict[str, str]] = {
    "en": {
        "no_range": "My report lists {name} as {val} without a reference range—what range does your practice typically look for?",
        "default": "Does my {name} result ({val}) look steady and appropriate for my age and health history?",
    },
    "es": {
        "no_range": "Mi informe muestra {name} como {val} sin rango de referencia; ¿qué rango suele esperar su consulta?",
        "default": "¿Mi resultado de {name} ({val}) es adecuado para mi edad e historial médico?",
    },
    "hi": {
        "no_range": "मेरी रिपोर्ट में {name} का मान {val} बिना संदर्भ सीमा के दिया गया है—सामान्यतः आप किस सीमा को देखते हैं?",
        "default": "क्या मेरी उम्र और स्वास्थ्य स्थिति के अनुसार {name} ({val}) का यह मान संतोषजनक है?",
    },
}

_GENERIC_EXPLANATION_TEMPLATES: Dict[str, str] = {
    "en": (
        "{name} is a specific laboratory measurement included on your report. "
        "Ask your clinician or ordering provider to walk through how it fits into your panel."
    ),
    "es": (
        "{name} es una medición de laboratorio específica de su informe. "
        "Su equipo médico puede explicarle exactamente qué evalúa en su caso particular."
    ),
    "hi": (
        "{name} आपकी रिपोर्ट की एक विशिष्ट लैब जांच है। "
        "आपकी व्यक्तिगत स्थिति में यह क्या दर्शाती है, इसके लिए अपने डॉक्टर से पूछें।"
    ),
}

_GENERAL_QUESTIONS_BY_LANG: Dict[str, Tuple[DoctorQuestion, ...]] = {
    "en": (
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
    ),
    "es": (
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
    ),
    "hi": (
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
    ),
}


def parse_numeric_value(raw: str) -> Optional[float]:
    """Extract numeric measurement from a value string like '13.4' or '1,250'."""
    cleaned = raw.strip().replace(",", "")
    m = _NUMERIC_VALUE_RE.match(cleaned)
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

    m_bound = _BOUNDED_RANGE_RE.match(cleaned)
    if m_bound:
        low = float(m_bound.group(1))
        high = float(m_bound.group(2))
        return (low, high, "bounded") if low <= high else (high, low, "bounded")

    m_upper = _UPPER_RANGE_RE.match(cleaned)
    if m_upper:
        op = m_upper.group(1).lower()
        val = float(m_upper.group(2))
        return None, val, ("upper_exclusive" if op == "<" else "upper_inclusive")

    m_lower = _LOWER_RANGE_RE.match(cleaned)
    if m_lower:
        op = m_lower.group(1)
        val = float(m_lower.group(2))
        return val, None, ("lower_exclusive" if op == ">" else "lower_inclusive")

    return None, None, "none"


def _compute_gauge_coords(
    value: float,
    vis_min: float,
    vis_max: float,
    range_low_anchor: float,
    range_high_anchor: Optional[float],
) -> Tuple[float, float, float]:
    """Map value and safe-zone endpoints onto a 0..100 visual bar."""
    total_span = max(vis_max - vis_min, 1e-6)
    r_start = round((range_low_anchor - vis_min) / total_span * 100, 1)
    r_end = 100.0 if range_high_anchor is None else round((range_high_anchor - vis_min) / total_span * 100, 1)
    g_pct = round(max(3.0, min(97.0, (value - vis_min) / total_span * 100)), 1)
    return g_pct, r_start, r_end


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
        pad = max(span * 0.4, abs(high) * 0.12, 1e-3)
        vis_min = min(low - pad, value - pad * 0.25) if value < low - pad else low - pad
        vis_max = max(high + pad, value + pad * 0.25) if value > high + pad else high + pad
        g_pct, r_start, r_end = _compute_gauge_coords(value, vis_min, vis_max, low, high)
        return status, near_boundary, g_pct, r_start, r_end

    if kind in ("upper_exclusive", "upper_inclusive") and high is not None:
        is_above = value >= high if kind == "upper_exclusive" else value > high
        status = "above_range" if is_above else "in_range"
        if not is_above and high > 0 and value >= high * 0.92:
            near_boundary = True
        vis_min = min(0.0, value * 0.9)
        vis_max = max(high * 1.45, value * 1.15, 1.0)
        g_pct, r_start, r_end = _compute_gauge_coords(value, vis_min, vis_max, 0.0, high)
        return status, near_boundary, g_pct, r_start, r_end

    if kind in ("lower_exclusive", "lower_inclusive") and low is not None:
        is_below = value <= low if kind == "lower_exclusive" else value < low
        status = "below_range" if is_below else "in_range"
        if not is_below and low > 0 and value <= low * 1.08:
            near_boundary = True
        vis_min = min(0.0, low * 0.35, value * 0.8)
        vis_max = max(low * 1.75, value * 1.15, 1.0)
        g_pct, r_start, r_end = _compute_gauge_coords(value, vis_min, vis_max, low, None)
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
    template = _RANGE_CONTEXT_TEMPLATES[lang][status]
    text = template.format(name=display_name, val=val_disp, ref=ref_raw)
    if status == "in_range" and near_boundary:
        text += _NEAR_BOUNDARY_NOTES[lang]
    return text


def _build_test_questions(
    lang: LanguageCode,
    display_name: str,
    value_raw: str,
    unit: str,
    ref_raw: str,
    status: RangeStatus,
) -> List[str]:
    val_disp = f"{value_raw} {unit}".strip()
    if status in ("above_range", "below_range"):
        direction = _DIRECTION_LABELS[lang][status]
        return [
            tpl.format(name=display_name, val=val_disp, ref=ref_raw, dir=direction)
            for tpl in _OUTSIDE_QUESTION_TEMPLATES[lang]
        ]
    key = "no_range" if status == "range_not_provided" else "default"
    return [_ROUTINE_QUESTION_TEMPLATES[lang][key].format(name=display_name, val=val_disp)]


def _build_summary(
    lang: LanguageCode,
    total: int,
    in_range: int,
    outside_names: List[str],
    no_range_count: int,
) -> Tuple[str, str]:
    outside_count = len(outside_names)
    if outside_count == 0 and no_range_count == 0:
        if lang == "es":
            return (
                f"Los {total} valores analizados están dentro del rango de referencia de su informe.",
                "Todos los resultados ingresados se encuentran dentro de los rangos suministrados por el laboratorio. Lleve una copia a su profesional de salud para revisarlos según sus síntomas y antecedentes.",
            )
        if lang == "hi":
            return (
                f"सभी {total} जांचे गए मान आपकी रिपोर्ट की संदर्भ सीमा के भीतर हैं।",
                "दर्ज किए गए सभी परिणाम लैब की सामान्य सीमा में हैं। अपनी समग्र सेहत और लक्षणों के आधार पर डॉक्टर से इनकी समीक्षा अवश्य करें।",
            )
        return (
            f"All {total} measured tests are inside the report's reference ranges.",
            "Every test with a listed reference range fell within the expected span on your report. "
            "It is still helpful to review these numbers with your healthcare professional alongside how you are feeling.",
        )

    if outside_count > 0:
        more_suffix = {
            "en": f", and {outside_count - 4} more",
            "es": " y otros",
            "hi": " और अन्य",
        }[lang]
        joined = ", ".join(outside_names[:4]) + (more_suffix if outside_count > 4 else "")
        if lang == "es":
            return (
                f"{in_range} de {total} pruebas están dentro del rango; {outside_count} están fuera del rango del informe.",
                f"Los resultados fuera del rango indicado ({joined}) son buenos puntos para conversar en su próxima consulta. Recuerde que un número fuera de rango por sí solo no es un diagnóstico.",
            )
        if lang == "hi":
            return (
                f"{total} में से {in_range} जांचें सामान्य सीमा में हैं; {outside_count} संदर्भ सीमा से बाहर हैं।",
                f"संदर्भ सीमा से बाहर के मान ({joined}) डॉक्टर के साथ चर्चा करने के लिए महत्वपूर्ण बिंदु हैं। ध्यान रखें कि केवल एक संख्या से किसी बीमारी का निदान नहीं होता।",
            )
        return (
            f"{in_range} of {total} tests are inside range; {outside_count} sit outside the report's reference range.",
            f"The value(s) outside the listed range—{joined}—are helpful priorities to discuss at your next appointment. "
            "Being outside a lab's reference range does not by itself diagnose a condition.",
        )

    if lang == "es":
        return (
            f"Se organizaron {total} resultados de laboratorio ({in_range} dentro del rango).",
            f"{no_range_count} prueba(s) no tenían rango de referencia en los datos ingresados; su médico podrá indicar los valores esperados.",
        )
    if lang == "hi":
        return (
            f"कुल {total} लैब परिणाम व्यवस्थित किए गए ({in_range} सामान्य सीमा के भीतर)।",
            f"{no_range_count} जांच में संदर्भ सीमा दर्ज नहीं थी; आपके डॉक्टर इसके लिए सही सीमा बता सकते हैं।",
        )
    return (
        f"Organized {total} lab results ({in_range} inside reference range).",
        f"{no_range_count} test(s) did not include a reference range. "
        "Your healthcare professional can clarify the expected range for your lab and health history.",
    )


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
        raw_name = item.test_name.strip()
        raw_value = item.value.strip()
        raw_unit = item.unit.strip()
        raw_range = item.reference_range.strip()

        kb_entry = lookup_test(raw_name)
        canonical_id = kb_entry["canonical_id"] if kb_entry else None
        cat_key = kb_entry["category"] if kb_entry else "other"
        category_label = CATEGORY_NAMES[cat_key][lang]
        display_name = kb_entry["names"][lang] if kb_entry else raw_name

        num_val = parse_numeric_value(raw_value)
        low, high, kind = parse_reference_range(raw_range)
        status, near_boundary, g_pct, r_start, r_end = evaluate_range(num_val, low, high, kind)

        if status == "in_range":
            in_range_count += 1
        elif status == "below_range":
            below_count += 1
            outside_names.append(display_name)
        elif status == "above_range":
            above_count += 1
            outside_names.append(display_name)
        else:
            no_range_count += 1

        what_it_measures = (
            kb_entry["measures"][lang]
            if kb_entry
            else _GENERIC_EXPLANATION_TEMPLATES[lang].format(name=display_name)
        )
        factors = kb_entry["factors"][lang] if kb_entry else []
        range_context = _build_range_context(
            lang, display_name, raw_value, raw_unit, raw_range, status, near_boundary
        )
        per_test_questions = _build_test_questions(
            lang, display_name, raw_value, raw_unit, raw_range, status
        )

        result_obj = AnalyzedTestResult(
            id=f"test-{idx + 1}",
            canonical_id=canonical_id,
            test_name=raw_name,
            display_name=display_name,
            category=category_label,
            value_raw=raw_value,
            numeric_value=num_val,
            unit=raw_unit,
            reference_range_raw=raw_range,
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
    doctor_questions.extend(_GENERAL_QUESTIONS_BY_LANG[lang])

    headline, details = _build_summary(lang, len(analyzed_results), in_range_count, outside_names, no_range_count)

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
        glossary=_GLOSSARY_BY_LANG[lang],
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


def _match_key(item: LabTestInput) -> Tuple[str, str, Optional[dict]]:
    kb = lookup_test(item.test_name)
    if kb:
        return kb["canonical_id"], kb["category"], kb
    norm = _SLUG_RE.sub("_", item.test_name.lower()).strip("_")
    return norm or item.test_name.lower(), "other", None


def _format_unit_mismatch(
    lang: LanguageCode,
    display_name: str,
    e_unit: str,
    r_unit: str,
) -> Tuple[str, str]:
    if lang == "es":
        return (
            f"Las unidades difieren ({e_unit or 'sin unidad'} vs. {r_unit or 'sin unidad'}). "
            "No se calcula un cambio numérico directo para evitar comparaciones incorrectas.",
            f"Mi prueba de {display_name} aparece en unidades distintas ({e_unit or 'sin unidad'} y {r_unit or 'sin unidad'}). ¿Cómo podemos compararlas de forma precisa?",
        )
    if lang == "hi":
        return (
            f"दोनों रिपोर्ट में इकाइयां (units) अलग हैं ({e_unit or 'नहीं दी'} बनाम {r_unit or 'नहीं दी'})। "
            "गलत तुलना से बचने के लिए सीधा अंतर नहीं निकाला गया है।",
            f"दोनों रिपोर्ट में {display_name} की इकाइयां अलग हैं ({e_unit or 'अनिर्दिष्ट'} और {r_unit or 'अनिर्दिष्ट'})—इन्हें सही तरीके से कैसे तुलना करें?",
        )
    return (
        f"Units differ between reports ({e_unit or 'none'} vs. {r_unit or 'none'}). "
        "Direct numeric subtraction is skipped so incompatible scales are not mixed.",
        f"My {display_name} reports used different units ({e_unit or 'unspecified'} vs. {r_unit or 'unspecified'}). Can we convert and compare these two dates together?",
    )


def _format_numeric_trend(
    lang: LanguageCode,
    display_name: str,
    e_val: str,
    r_val: str,
    r_unit: str,
    abs_change: float,
    pct_change: Optional[float],
    needs_question: bool,
    e_when: str,
    r_when: str,
) -> Tuple[str, Optional[str]]:
    sign = "+" if abs_change > 0 else ""
    pct_txt = f" ({sign}{pct_change}%)" if pct_change is not None else ""
    unit_suffix = f" {r_unit}" if r_unit else ""

    if lang == "es":
        summary = f"Cambió de {e_val} a {r_val}{unit_suffix} ({sign}{abs_change:g}{pct_txt})."
        question = (
            f"Mi {display_name} cambió de {e_val} a {r_val}{unit_suffix} entre estas fechas. ¿Este cambio es significativo para mí?"
            if needs_question
            else None
        )
        return summary, question

    if lang == "hi":
        summary = f"{e_val} से बदलकर {r_val}{unit_suffix} हुआ ({sign}{abs_change:g}{pct_txt})।"
        question = (
            f"मेरा {display_name} इन दो तारीखों के बीच {e_val} से {r_val}{unit_suffix} हो गया। क्या यह बदलाव महत्वपूर्ण है?"
            if needs_question
            else None
        )
        return summary, question

    summary = f"Moved from {e_val} to {r_val}{unit_suffix} ({sign}{abs_change:g}{unit_suffix}{pct_txt})."
    question = (
        f"My {display_name} moved from {e_val} to {r_val}{unit_suffix} between {e_when} and {r_when}. Is this shift clinically meaningful?"
        if needs_question
        else None
    )
    return summary, question


def compare_reports(req: CompareRequest) -> CompareResponse:
    """Compare two dated lab reports when test names and units match."""
    lang = req.language

    earlier_map: Dict[str, Tuple[LabTestInput, str, Optional[dict]]] = {}
    for item in req.earlier_tests:
        key, cat_key, kb = _match_key(item)
        earlier_map[key] = (item, cat_key, kb)

    recent_map: Dict[str, Tuple[LabTestInput, str, Optional[dict]]] = {}
    for item in req.recent_tests:
        key, cat_key, kb = _match_key(item)
        recent_map[key] = (item, cat_key, kb)

    comparisons: List[ComparisonItem] = []
    comparison_questions: List[str] = []
    unit_mismatch_count = 0

    for key, (r_item, cat_key, r_kb) in recent_map.items():
        if key not in earlier_map:
            continue
        e_item, _, e_kb = earlier_map[key]
        kb = r_kb or e_kb
        display_name = kb["names"][lang] if kb else r_item.test_name.strip()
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
            trend_summary, question = _format_unit_mismatch(lang, display_name, e_unit, r_unit)
        elif e_num is None or r_num is None:
            direction = "non_numeric"
            if lang == "es":
                trend_summary = f"Informado como '{e_item.value}' y luego '{r_item.value}'."
            elif lang == "hi":
                trend_summary = f"पहले '{e_item.value}' और बाद में '{r_item.value}' दर्ज किया गया।"
            else:
                trend_summary = f"Reported as '{e_item.value}' then '{r_item.value}'."
        else:
            raw_delta = round(r_num - e_num, 3)
            abs_change = 0.0 if raw_delta == 0 else raw_delta
            pct_change = round((abs_change / e_num) * 100, 1) if e_num != 0 else None
            if abs_change > 0:
                direction = "increased"
            elif abs_change < 0:
                direction = "decreased"
            else:
                direction = "unchanged"

            needs_question = r_status in ("above_range", "below_range") or e_status != r_status
            trend_summary, question = _format_numeric_trend(
                lang=lang,
                display_name=display_name,
                e_val=e_item.value.strip(),
                r_val=r_item.value.strip(),
                r_unit=r_unit,
                abs_change=abs_change,
                pct_change=pct_change,
                needs_question=needs_question,
                e_when=req.earlier_date or req.earlier_label,
                r_when=req.recent_date or req.recent_label,
            )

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
    headline_templates = {
        "en": f"Compared {matched_count} matching test(s) across your two reports.",
        "es": f"Se compararon {matched_count} pruebas coincidentes entre ambos informes.",
        "hi": f"दोनों रिपोर्ट के बीच {matched_count} मिलती-जुलती जांचों की तुलना की गई।",
    }

    return CompareResponse(
        language=lang,
        disclaimer=DISCLAIMERS[lang],
        earlier_label=req.earlier_label,
        earlier_date=req.earlier_date,
        recent_label=req.recent_label,
        recent_date=req.recent_date,
        headline=headline_templates[lang],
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
