"""Plain-language medical laboratory knowledge base and multilingual translations.

Every explanation is strictly educational and non-diagnostic. It describes what
each measurement generally checks in everyday language, common non-diagnostic
influences on lab values, and neutral questions a patient may bring to a
qualified healthcare professional.
"""

from functools import lru_cache
import re
from typing import Dict, List, Optional, Tuple

DISCLAIMERS: Dict[str, str] = {
    "en": (
        "Educational Information Only — Not Medical Advice: PlainLabs helps you "
        "read laboratory terminology and organize questions for your appointment. "
        "It does not diagnose medical conditions, prescribe medicines, or recommend "
        "treatments. Always review your full report—especially any value outside "
        "the listed reference range or any new symptoms—with a qualified healthcare "
        "professional."
    ),
    "es": (
        "Solo información educativa — No es consejo médico: PlainLabs le ayuda a "
        "comprender la terminología de laboratorio y a preparar preguntas para su "
        "cita. No diagnostica enfermedades, no receta medicamentos ni recomienda "
        "tratamientos. Revise siempre su informe completo —especialmente cualquier "
        "valor fuera del rango de referencia o cualquier síntoma— con un profesional "
        "de la salud calificado."
    ),
    "hi": (
        "केवल शैक्षिक जानकारी — चिकित्सीय सलाह नहीं: PlainLabs आपको लैब रिपोर्ट के "
        "शब्दों को सरल भाषा में समझने और डॉक्टर से पूछने के लिए प्रश्न तैयार करने में "
        "मदद करता है। यह किसी बीमारी का निदान (diagnosis) नहीं करता, दवा नहीं बताता "
        "और उपचार की सलाह नहीं देता। अपनी पूरी रिपोर्ट—विशेषकर संदर्भ सीमा से बाहर "
        "के मान या किसी भी लक्षण—पर योग्य डॉक्टर से अवश्य चर्चा करें।"
    ),
}

CATEGORY_NAMES: Dict[str, Dict[str, str]] = {
    "blood_counts": {
        "en": "Blood Counts (CBC)",
        "es": "Conteo Sanguíneo (Biometría)",
        "hi": "रक्त कोशिकाएं (CBC)",
    },
    "lipids": {
        "en": "Cholesterol & Heart Lipids",
        "es": "Colesterol y Lípidos",
        "hi": "कोलेस्ट्रॉल और लिपिड",
    },
    "metabolic": {
        "en": "Blood Sugar & Electrolytes",
        "es": "Azúcar en Sangre y Electrolitos",
        "hi": "रक्त शर्करा और इलेक्ट्रोलाइट्स",
    },
    "kidney": {
        "en": "Kidney Function",
        "es": "Función Renal",
        "hi": "किडनी (गुर्दे) की कार्यप्रणाली",
    },
    "liver": {
        "en": "Liver & Proteins",
        "es": "Hígado y Proteínas",
        "hi": "लिवर (यकृत) और प्रोटीन",
    },
    "thyroid": {
        "en": "Thyroid Hormones",
        "es": "Hormonas Tiroideas",
        "hi": "थायरॉइड हार्मोन",
    },
    "vitamins_iron": {
        "en": "Vitamins & Iron Stores",
        "es": "Vitaminas y Hierro",
        "hi": "विटामिन और आयरन",
    },
    "other": {
        "en": "General Lab Measurements",
        "es": "Mediciones Generales",
        "hi": "अन्य सामान्य जांच",
    },
}

STATUS_LABELS: Dict[str, Dict[str, str]] = {
    "in_range": {
        "en": "Inside Reference Range",
        "es": "Dentro del Rango",
        "hi": "सामान्य सीमा के भीतर",
    },
    "below_range": {
        "en": "Below Reference Range",
        "es": "Por Debajo del Rango",
        "hi": "संदर्भ सीमा से कम",
    },
    "above_range": {
        "en": "Above Reference Range",
        "es": "Por Encima del Rango",
        "hi": "संदर्भ सीमा से अधिक",
    },
    "range_not_provided": {
        "en": "Reference Range Not Provided",
        "es": "Sin Rango de Referencia",
        "hi": "संदर्भ सीमा उपलब्ध नहीं",
    },
    "qualitative": {
        "en": "Reported Text Result",
        "es": "Resultado Descriptivo",
        "hi": "विवरणात्मक परिणाम",
    },
}

GLOSSARY: List[Dict[str, Dict[str, str]]] = [
    {
        "term": {
            "en": "Reference Range",
            "es": "Rango de Referencia",
            "hi": "संदर्भ सीमा (Reference Range)",
        },
        "definition": {
            "en": "The span of values commonly seen in healthy people tested by that specific laboratory. Ranges can vary slightly between labs, ages, and testing equipment.",
            "es": "El intervalo de valores observado comúnmente en personas sanas analizadas por ese laboratorio. Puede variar ligeramente según el laboratorio, la edad y el equipo.",
            "hi": "स्वस्थ लोगों में उस विशेष लैब द्वारा देखे जाने वाले मानों की सामान्य सीमा। यह सीमा अलग-अलग लैब, उम्र और मशीन के अनुसार थोड़ी भिन्न हो सकती है।",
        },
    },
    {
        "term": {
            "en": "Fasting Sample",
            "es": "Muestra en Ayunas",
            "hi": "खाली पेट नमूना (Fasting)",
        },
        "definition": {
            "en": "A blood draw taken after not eating or drinking anything except water for 8 to 12 hours. Eating beforehand can temporarily shift glucose and triglycerides.",
            "es": "Una extracción de sangre realizada tras 8 a 12 horas sin comer ni beber nada salvo agua. Comer antes puede cambiar temporalmente la glucosa y los triglicéridos.",
            "hi": "8 से 12 घंटे तक पानी के अलावा कुछ भी खाए-पिए बिना लिया गया रक्त का नमूना। पहले भोजन करने से शुगर और ट्राइग्लिसराइड्स अस्थायी रूप से बदल सकते हैं।",
        },
    },
    {
        "term": {
            "en": "Lipoproteins (LDL & HDL)",
            "es": "Lipoproteínas (LDL y HDL)",
            "hi": "लिपोप्रोटीन (LDL और HDL)",
        },
        "definition": {
            "en": "Tiny protein-and-fat carriers that transport cholesterol through the bloodstream.",
            "es": "Pequeños transportadores de grasa y proteína que llevan el colesterol por el torrente sanguíneo.",
            "hi": "रक्त में कोलेस्ट्रॉल को ले जाने वाले छोटे प्रोटीन और वसा के वाहक।",
        },
    },
    {
        "term": {
            "en": "Electrolytes",
            "es": "Electrolitos",
            "hi": "इलेक्ट्रोलाइट्स",
        },
        "definition": {
            "en": "Minerals in the blood (such as sodium, potassium, and chloride) that carry small electrical charges and help regulate fluid balance, nerves, and muscles.",
            "es": "Minerales en la sangre (como sodio, potasio y cloruro) que ayudan a regular el equilibrio de líquidos, los nervios y los músculos.",
            "hi": "रक्त में मौजूद खनिज (जैसे सोडियम, पोटेशियम) जो शरीर में पानी के संतुलन, नसों और मांसपेशियों के काम में मदद करते हैं।",
        },
    },
    {
        "term": {
            "en": "Hemoglobin & Red Blood Cells",
            "es": "Hemoglobina y Glóbulos Rojos",
            "hi": "हीमोग्लोबिन और लाल रक्त कोशिकाएं",
        },
        "definition": {
            "en": "Red blood cells carry oxygen from your lungs to the rest of your body, and hemoglobin is the iron-rich protein inside them that holds that oxygen.",
            "es": "Los glóbulos rojos llevan oxígeno desde los pulmones al cuerpo, y la hemoglobina es la proteína rica en hierro dentro de ellos que sujeta ese oxígeno.",
            "hi": "लाल रक्त कोशिकाएं फेफड़ों से पूरे शरीर में ऑक्सीजन पहुंचाती हैं, और हीमोग्लोबिन उनके अंदर का प्रोटीन है जो ऑक्सीजन को थामता है।",
        },
    },
    {
        "term": {
            "en": "Enzymes (ALT, AST, ALP)",
            "es": "Enzimas (ALT, AST, ALP)",
            "hi": "एंजाइम (ALT, AST, ALP)",
        },
        "definition": {
            "en": "Proteins inside cells—especially liver and muscle cells—that speed up natural chemical reactions. Small amounts normally circulate in the blood.",
            "es": "Proteínas dentro de las células, especialmente del hígado y músculos, que aceleran reacciones químicas. Pequeñas cantidades circulan normalmente en sangre.",
            "hi": "कोशिकाओं (विशेषकर लिवर और मांसपेशियों) के अंदर मौजूद प्रोटीन जो रासायनिक क्रियाओं में मदद करते हैं। रक्त में इनकी थोड़ी मात्रा सामान्य है।",
        },
    },
]


def _entry(
    canonical_id: str,
    category: str,
    aliases: List[str],
    default_unit: str,
    typical_range: str,
    names: Dict[str, str],
    measures: Dict[str, str],
    factors: Dict[str, List[str]],
) -> dict:
    return {
        "canonical_id": canonical_id,
        "category": category,
        "aliases": aliases,
        "default_unit": default_unit,
        "typical_range": typical_range,
        "names": names,
        "measures": measures,
        "factors": factors,
    }


TESTS_DB: List[dict] = [
    # --- Complete Blood Count (CBC) ---
    _entry(
        "hemoglobin",
        "blood_counts",
        ["hemoglobin", "hgb", "hb", "haemoglobin"],
        "g/dL",
        "12.0 - 16.0",
        {"en": "Hemoglobin (Hgb)", "es": "Hemoglobina (Hgb)", "hi": "हीमोग्लोबिन (Hemoglobin)"},
        {
            "en": "Measures the oxygen-carrying protein inside your red blood cells, showing how well blood can transport oxygen throughout the body.",
            "es": "Mide la proteína que transporta oxígeno dentro de los glóbulos rojos, indicando qué tan bien circula el oxígeno por el cuerpo.",
            "hi": "यह लाल रक्त कोशिकाओं में मौजूद उस प्रोटीन को मापता है जो फेफड़ों से पूरे शरीर में ऑक्सीजन ले जाता है।",
        },
        {
            "en": ["Hydration level at the time of blood draw", "Altitude or recent physical activity", "Laboratory reference differences by age or sex"],
            "es": ["Nivel de hidratación al tomar la muestra", "Altitud o actividad física reciente", "Diferencias de rango según edad o sexo"],
            "hi": ["जांच के समय शरीर में पानी (हाइड्रेशन) का स्तर", "ऊंचाई या हाल ही का व्यायाम", "उम्र या लिंग के अनुसार संदर्भ सीमा में अंतर"],
        },
    ),
    _entry(
        "hematocrit",
        "blood_counts",
        ["hematocrit", "hct", "pcv", "packed cell volume"],
        "%",
        "36.0 - 48.0",
        {"en": "Hematocrit (Hct)", "es": "Hematocrito (Hct)", "hi": "हेमेटोक्रिट (Hematocrit / PCV)"},
        {
            "en": "Measures the percentage of your total blood volume made up of red blood cells.",
            "es": "Mide el porcentaje del volumen total de su sangre que corresponde a glóbulos rojos.",
            "hi": "यह आपके कुल रक्त में लाल रक्त कोशिकाओं के प्रतिशत को मापता है।",
        },
        {
            "en": ["Fluid intake or dehydration", "Recent blood donation or altitude"],
            "es": ["Ingesta de líquidos o deshidratación", "Donación reciente o altitud"],
            "hi": ["पानी पीने की मात्रा या पानी की कमी", "हाल में रक्तदान या ऊंचाई"],
        },
    ),
    _entry(
        "rbc",
        "blood_counts",
        ["rbc", "red blood cell", "red blood cells", "rbc count", "erythrocytes"],
        "million/uL",
        "4.1 - 5.6",
        {"en": "Red Blood Cell Count (RBC)", "es": "Glóbulos Rojos (RBC)", "hi": "लाल रक्त कोशिकाएं (RBC)"},
        {
            "en": "Counts the number of red blood cells in a small sample of blood; these cells carry oxygen from the lungs to tissues.",
            "es": "Cuenta la cantidad de glóbulos rojos en la muestra; estas células llevan oxígeno de los pulmones a los tejidos.",
            "hi": "यह रक्त में लाल रक्त कोशिकाओं की संख्या गिनता है, जो शरीर के ऊतकों तक ऑक्सीजन पहुंचाती हैं।",
        },
        {
            "en": ["Hydration status", "Living at higher altitudes"],
            "es": ["Estado de hidratación", "Vivir a mayor altitud"],
            "hi": ["हाइड्रेशन का स्तर", "ऊंचे स्थान पर रहना"],
        },
    ),
    _entry(
        "wbc",
        "blood_counts",
        ["wbc", "white blood cell", "white blood cells", "wbc count", "leukocytes", "tlc", "total leukocyte count"],
        "10^3/uL",
        "4.0 - 10.5",
        {"en": "White Blood Cell Count (WBC)", "es": "Glóbulos Blancos (WBC)", "hi": "श्वेत रक्त कोशिकाएं (WBC)"},
        {
            "en": "Counts immune-system cells in the blood that help the body respond to everyday germs, inflammation, or healing.",
            "es": "Cuenta las células del sistema inmunitario en la sangre que ayudan al cuerpo frente a gérmenes o inflamación.",
            "hi": "यह रक्त में प्रतिरक्षा (इम्यून) कोशिकाओं की संख्या मापता है जो संक्रमण और सूजन से लड़ने में मदद करती हैं।",
        },
        {
            "en": ["Recent mild cold or viral recovery", "Physical stress, intense exercise, or time of day", "Certain routine medications"],
            "es": ["Resfriado reciente o recuperación viral", "Estrés físico, ejercicio intenso o momento del día", "Ciertos medicamentos habituales"],
            "hi": ["हाल में हुआ हल्का जुकाम या संक्रमण से उबरना", "शारीरिक तनाव, तेज व्यायाम या दिन का समय", "कुछ नियमित दवाइयां"],
        },
    ),
    _entry(
        "platelets",
        "blood_counts",
        ["platelets", "platelet count", "plt", "thrombocytes"],
        "10^3/uL",
        "150 - 400",
        {"en": "Platelets (PLT)", "es": "Plaquetas (PLT)", "hi": "प्लेटलेट्स (Platelets)"},
        {
            "en": "Counts tiny cell fragments that help blood clump together normally when you get a cut or bruise.",
            "es": "Cuenta pequeños fragmentos celulares que ayudan a la coagulación normal ante un corte o golpe.",
            "hi": "यह रक्त में मौजूद उन छोटे कणों को गिनता है जो चोट लगने पर खून बहने से रोकने (थक्का जमाने) में मदद करते हैं।",
        },
        {
            "en": ["Recent viral illness recovery", "Lab sample clumping or timing"],
            "es": ["Recuperación tras una infección viral", "Condiciones de la muestra de laboratorio"],
            "hi": ["हाल के वायरल बुखार से उबरना", "सैंपल लेने या प्रोसेस करने का तरीका"],
        },
    ),
    _entry(
        "mcv",
        "blood_counts",
        ["mcv", "mean corpuscular volume"],
        "fL",
        "80 - 100",
        {"en": "Mean Corpuscular Volume (MCV)", "es": "Volumen Corpuscular Medio (VCM)", "hi": "MCV (लाल कोशिका का औसत आकार)"},
        {
            "en": "Measures the average size of your red blood cells.",
            "es": "Mide el tamaño promedio de sus glóbulos rojos.",
            "hi": "यह आपकी लाल रक्त कोशिकाओं के औसत आकार को मापता है।",
        },
        {
            "en": ["Overall nutrient levels such as iron, B12, or folate", "Normal individual variation"],
            "es": ["Niveles generales de hierro, B12 o folato", "Variación individual normal"],
            "hi": ["आयरन, विटामिन B12 या फोलेट का स्तर", "सामान्य व्यक्तिगत भिन्नता"],
        },
    ),
    _entry(
        "mch",
        "blood_counts",
        ["mch", "mean corpuscular hemoglobin"],
        "pg",
        "27 - 33",
        {"en": "Mean Corpuscular Hemoglobin (MCH)", "es": "Hemoglobina Corpuscular Media (HCM)", "hi": "MCH"},
        {
            "en": "Estimates the average amount of hemoglobin inside each red blood cell.",
            "es": "Estima la cantidad promedio de hemoglobina dentro de cada glóbulo rojo.",
            "hi": "यह हर लाल रक्त कोशिका के भीतर मौजूद हीमोग्लोबिन की औसत मात्रा बताता है।",
        },
        {
            "en": ["Usually interpreted alongside Hemoglobin and MCV"],
            "es": ["Suele interpretarse junto con Hemoglobina y VCM"],
            "hi": ["इसे आमतौर पर हीमोग्लोबिन और MCV के साथ देखा जाता है"],
        },
    ),
    _entry(
        "rdw",
        "blood_counts",
        ["rdw", "rdw-cv", "red cell distribution width"],
        "%",
        "11.5 - 14.5",
        {"en": "Red Cell Distribution Width (RDW)", "es": "Amplitud de Distribución Eritrocitaria (ADE/RDW)", "hi": "RDW"},
        {
            "en": "Shows how much your red blood cells vary in size from one another.",
            "es": "Muestra cuánto varían en tamaño los glóbulos rojos entre sí.",
            "hi": "यह बताता है कि आपकी लाल रक्त कोशिकाओं के आकार में आपस में कितना अंतर है।",
        },
        {
            "en": ["Interpreted together with MCV and hemoglobin"],
            "es": ["Se interpreta junto con VCM y hemoglobina"],
            "hi": ["इसे MCV और हीमोग्लोबिन के साथ मिलाकर समझा जाता है"],
        },
    ),
    _entry(
        "neutrophils",
        "blood_counts",
        ["neutrophils", "neutrophil", "neutrophils %", "segs", "polymorphs"],
        "%",
        "40 - 70",
        {"en": "Neutrophils", "es": "Neutrófilos", "hi": "न्यूट्रोफिल्स (Neutrophils)"},
        {
            "en": "Measures a major type of white blood cell that responds quickly to everyday bacteria and tissue stress.",
            "es": "Mide un tipo principal de glóbulo blanco que responde rápidamente ante bacterias o estrés físico.",
            "hi": "यह श्वेत रक्त कोशिकाओं का एक प्रमुख प्रकार है जो जीवाणुओं और शारीरिक तनाव पर तुरंत प्रतिक्रिया करता है।",
        },
        {
            "en": ["Exercise, stress, or recent minor infection"],
            "es": ["Ejercicio, estrés o infección leve reciente"],
            "hi": ["व्यायाम, तनाव या हाल का कोई हल्का संक्रमण"],
        },
    ),
    _entry(
        "lymphocytes",
        "blood_counts",
        ["lymphocytes", "lymphocyte", "lymphocytes %"],
        "%",
        "20 - 40",
        {"en": "Lymphocytes", "es": "Linfocitos", "hi": "लिम्फोसाइट्स (Lymphocytes)"},
        {
            "en": "Measures white blood cells involved in recognizing viruses and coordinating immune memory.",
            "es": "Mide glóbulos blancos encargados de reconocer virus y coordinar la memoria inmunitaria.",
            "hi": "यह श्वेत रक्त कोशिकाओं का वह प्रकार है जो वायरस की पहचान और प्रतिरक्षा स्मृति में मदद करता है।",
        },
        {
            "en": ["Recent viral cold or recovery", "Time of day"],
            "es": ["Resfriado viral reciente o recuperación", "Hora del día"],
            "hi": ["हाल का वायरल संक्रमण या उससे उबरना", "दिन का समय"],
        },
    ),
    # --- Lipids ---
    _entry(
        "total_cholesterol",
        "lipids",
        ["total cholesterol", "cholesterol, total", "cholesterol total", "cholesterol"],
        "mg/dL",
        "< 200",
        {"en": "Total Cholesterol", "es": "Colesterol Total", "hi": "कुल कोलेस्ट्रॉल (Total Cholesterol)"},
        {
            "en": "Adds together the different types of cholesterol—a waxy substance your body uses to build cells and hormones—circulating in your blood.",
            "es": "Suma los distintos tipos de colesterol—una sustancia cerosa que el cuerpo usa para células y hormonas—en la sangre.",
            "hi": "यह रक्त में मौजूद विभिन्न प्रकार के कोलेस्ट्रॉल का कुल जोड़ है, जिसका उपयोग शरीर कोशिकाएं और हार्मोन बनाने में करता है।",
        },
        {
            "en": ["Recent diet patterns", "Genetics and age", "Whether other lipid sub-fractions (HDL vs. LDL) are balanced"],
            "es": ["Hábitos recientes de alimentación", "Genética y edad", "Equilibrio entre HDL y LDL"],
            "hi": ["हाल की खान-पान की आदतें", "आनुवंशिकता और उम्र", "HDL और LDL का संतुलन"],
        },
    ),
    _entry(
        "ldl",
        "lipids",
        ["ldl", "ldl cholesterol", "ldl-c", "ldl cholesterol calc", "low density lipoprotein"],
        "mg/dL",
        "< 100",
        {"en": "LDL Cholesterol", "es": "Colesterol LDL", "hi": "LDL कोलेस्ट्रॉल"},
        {
            "en": "Measures low-density lipoprotein cholesterol, which delivers cholesterol to tissues; higher levels over time can build up in blood vessel walls.",
            "es": "Mide el colesterol transportado por lipoproteínas de baja densidad; niveles altos prolongados pueden acumularse en las arterias.",
            "hi": "यह कम घनत्व वाले लिपोप्रोटीन कोलेस्ट्रॉल को मापता है; लंबे समय तक इसका स्तर अधिक रहने पर नसों की दीवारों में जमाव हो सकता है।",
        },
        {
            "en": ["Food intake in the weeks before testing", "Inherited cholesterol traits", "Fasting vs. non-fasting calculation"],
            "es": ["Alimentación previa", "Rasgos hereditarios", "Cálculo en ayunas o sin ayunas"],
            "hi": ["पिछले कुछ हफ्तों का खान-पान", "पारिवारिक/आनुवंशिक कारण", "खाली पेट या भोजन के बाद की जांच"],
        },
    ),
    _entry(
        "hdl",
        "lipids",
        ["hdl", "hdl cholesterol", "hdl-c", "high density lipoprotein"],
        "mg/dL",
        "> 40",
        {"en": "HDL Cholesterol", "es": "Colesterol HDL", "hi": "HDL कोलेस्ट्रॉल"},
        {
            "en": "Measures high-density lipoprotein cholesterol, which helps sweep extra cholesterol out of the bloodstream back to the liver.",
            "es": "Mide el colesterol HDL, que ayuda a recoger el exceso de colesterol de la sangre hacia el hígado.",
            "hi": "यह उच्च घनत्व वाले लिपोप्रोटीन कोलेस्ट्रॉल को मापता है, जो रक्त से अतिरिक्त कोलेस्ट्रॉल को लिवर तक वापस ले जाने में मदद करता है।",
        },
        {
            "en": ["Regular physical activity", "Genetics and smoking status"],
            "es": ["Actividad física regular", "Genética y tabaquismo"],
            "hi": ["नियमित शारीरिक गतिविधि", "आनुवंशिकता और जीवनशैली"],
        },
    ),
    _entry(
        "triglycerides",
        "lipids",
        ["triglycerides", "triglyceride", "tg", "trigs"],
        "mg/dL",
        "< 150",
        {"en": "Triglycerides", "es": "Triglicéridos", "hi": "ट्राइग्लिसराइड्स (Triglycerides)"},
        {
            "en": "Measures a common type of blood fat that stores extra energy from food between meals.",
            "es": "Mide un tipo común de grasa en sangre que almacena energía extra de los alimentos entre comidas.",
            "hi": "यह रक्त में मौजूद एक सामान्य वसा (फैट) को मापता है जो भोजन से मिलने वाली अतिरिक्त ऊर्जा को जमा रखता है।",
        },
        {
            "en": ["Whether you fasted 8–12 hours before the test", "Recent sugary drinks, refined carbs, or alcohol"],
            "es": ["Si estuvo en ayunas 8–12 horas antes", "Consumo reciente de azúcares, harinas o alcohol"],
            "hi": ["जांच से पहले 8–12 घंटे खाली पेट थे या नहीं", "हाल में मीठे पेय या भारी भोजन का सेवन"],
        },
    ),
    # --- Metabolic / Blood Sugar ---
    _entry(
        "glucose",
        "metabolic",
        ["glucose", "fasting glucose", "blood glucose", "glucose, fasting", "fbs", "blood sugar", "random glucose"],
        "mg/dL",
        "70 - 99",
        {"en": "Blood Glucose (Sugar)", "es": "Glucosa en Sangre", "hi": "रक्त शर्करा (Blood Glucose)"},
        {
            "en": "Measures the amount of sugar (your body's main fuel) circulating in your blood at the moment the sample was taken.",
            "es": "Mide la cantidad de azúcar (el combustible principal del cuerpo) en la sangre en el momento de la muestra.",
            "hi": "यह जांच के समय आपके रक्त में मौजूद शुगर (शरीर की मुख्य ऊर्जा) की मात्रा को मापता है।",
        },
        {
            "en": ["Whether you ate or drank anything besides water beforehand", "Recent sleep, stress, or illness", "Time of day"],
            "es": ["Si comió o bebió algo distinto de agua antes", "Sueño, estrés o malestar reciente", "Hora del día"],
            "hi": ["जांच से पहले कुछ खाया या पिया था या नहीं", "नींद, तनाव या हाल की बीमारी", "दिन का समय"],
        },
    ),
    _entry(
        "hba1c",
        "metabolic",
        ["hba1c", "hemoglobin a1c", "a1c", "glycated hemoglobin", "glycosylated hemoglobin"],
        "%",
        "4.0 - 5.6",
        {"en": "Hemoglobin A1c (HbA1c)", "es": "Hemoglobina Glicosilada (HbA1c)", "hi": "HbA1c (औसत शुगर)"},
        {
            "en": "Reflects your average blood sugar levels over roughly the past 2 to 3 months by checking how much sugar is attached to hemoglobin.",
            "es": "Refleja su nivel promedio de azúcar en sangre durante los últimos 2 a 3 meses.",
            "hi": "यह पिछले लगभग 2 से 3 महीनों के दौरान आपके रक्त में शुगर के औसत स्तर को दर्शाता है।",
        },
        {
            "en": ["Does not require fasting on test day", "Red blood cell turnover differences (such as low iron) can occasionally affect readings"],
            "es": ["No requiere ayuno el día del análisis", "Cambios en los glóbulos rojos pueden influir ocasionalmente"],
            "hi": ["इसके लिए खाली पेट रहना जरूरी नहीं होता", "लाल रक्त कोशिकाओं के बदलाव कभी-कभी मान को प्रभावित कर सकते हैं"],
        },
    ),
    _entry(
        "sodium",
        "metabolic",
        ["sodium", "na", "na+", "serum sodium"],
        "mmol/L",
        "136 - 145",
        {"en": "Sodium (Na)", "es": "Sodio (Na)", "hi": "सोडियम (Sodium)"},
        {
            "en": "Measures an essential electrolyte that helps balance fluids in your body and supports nerve and muscle signaling.",
            "es": "Mide un electrolito esencial que equilibra los líquidos del cuerpo y ayuda a nervios y músculos.",
            "hi": "यह एक प्रमुख इलेक्ट्रोलाइट है जो शरीर में पानी के संतुलन तथा नसों व मांसपेशियों के संकेतों में मदद करता है।",
        },
        {
            "en": ["Hydration level", "Certain blood pressure or water-balance medications"],
            "es": ["Nivel de hidratación", "Ciertos medicamentos para presión o líquidos"],
            "hi": ["शरीर में पानी की मात्रा", "कुछ नियमित दवाइयां"],
        },
    ),
    _entry(
        "potassium",
        "metabolic",
        ["potassium", "k", "k+", "serum potassium"],
        "mmol/L",
        "3.5 - 5.1",
        {"en": "Potassium (K)", "es": "Potasio (K)", "hi": "पोटेशियम (Potassium)"},
        {
            "en": "Measures an electrolyte needed for steady heartbeats, muscle contraction, and nerve function.",
            "es": "Mide un electrolito necesario para el ritmo cardíaco, los músculos y los nervios.",
            "hi": "यह दिल की धड़कन, मांसपेशियों के संकुचन और नसों के काम के लिए आवश्यक खनिज है।",
        },
        {
            "en": ["Sample handling (squeezing fist during draw can mildly raise lab potassium)", "Hydration or certain medications"],
            "es": ["Manejo de la muestra al extraer sangre", "Hidratación o ciertos medicamentos"],
            "hi": ["रक्त का नमूना लेने का तरीका", "हाइड्रेशन या कुछ दवाइयां"],
        },
    ),
    _entry(
        "chloride",
        "metabolic",
        ["chloride", "cl", "cl-"],
        "mmol/L",
        "98 - 107",
        {"en": "Chloride (Cl)", "es": "Cloruro (Cl)", "hi": "क्लोराइड (Chloride)"},
        {
            "en": "Measures an electrolyte that works alongside sodium to keep body fluids and acid-base levels balanced.",
            "es": "Mide un electrolito que trabaja con el sodio para mantener el equilibrio de líquidos y acidez.",
            "hi": "यह सोडियम के साथ मिलकर शरीर में तरल पदार्थ और अम्ल-क्षार संतुलन बनाए रखने में मदद करता है।",
        },
        {
            "en": ["Fluid balance and hydration"],
            "es": ["Equilibrio de líquidos e hidratación"],
            "hi": ["पानी का संतुलन और हाइड्रेशन"],
        },
    ),
    _entry(
        "calcium",
        "metabolic",
        ["calcium", "ca", "serum calcium", "calcium total"],
        "mg/dL",
        "8.6 - 10.2",
        {"en": "Calcium (Ca)", "es": "Calcio (Ca)", "hi": "कैल्शियम (Calcium)"},
        {
            "en": "Measures calcium circulating in your blood, which supports bones, muscles, nerves, and blood clotting.",
            "es": "Mide el calcio en la sangre, importante para huesos, músculos, nervios y coagulación.",
            "hi": "यह रक्त में मौजूद कैल्शियम को मापता है, जो हड्डियों, मांसपेशियों और नसों के लिए जरूरी है।",
        },
        {
            "en": ["Blood protein (albumin) levels", "Vitamin D levels and hydration"],
            "es": ["Niveles de proteína (albúmina)", "Vitamina D e hidratación"],
            "hi": ["रक्त में एल्ब्यूमिन प्रोटीन का स्तर", "विटामिन D और पानी का स्तर"],
        },
    ),
    # --- Kidney ---
    _entry(
        "creatinine",
        "kidney",
        ["creatinine", "serum creatinine", "creat", "cr"],
        "mg/dL",
        "0.60 - 1.20",
        {"en": "Creatinine", "es": "Creatinina", "hi": "क्रिएटिनिन (Creatinine)"},
        {
            "en": "Measures a normal waste product from everyday muscle use that healthy kidneys filter out into urine.",
            "es": "Mide un producto de desecho normal del uso muscular que los riñones filtran hacia la orina.",
            "hi": "यह मांसपेशियों के सामान्य उपयोग से बनने वाला एक अपशिष्ट पदार्थ है जिसे किडनी रक्त से छानकर बाहर निकालती है।",
        },
        {
            "en": ["Muscle mass (higher muscle mass naturally produces slightly more)", "Hydration or heavy exercise right before the draw", "High-protein meals or creatine supplements"],
            "es": ["Masa muscular", "Hidratación o ejercicio intenso reciente", "Comidas muy ricas en proteína o creatina"],
            "hi": ["मांसपेशियों की मात्रा", "पानी की कमी या जांच से पहले भारी व्यायाम", "प्रोटीन या क्रिएटिन सप्लीमेंट"],
        },
    ),
    _entry(
        "bun",
        "kidney",
        ["bun", "blood urea nitrogen", "urea", "urea nitrogen"],
        "mg/dL",
        "7 - 20",
        {"en": "Blood Urea Nitrogen (BUN)", "es": "Nitrógeno Ureico en Sangre (BUN)", "hi": "यूरिया / BUN"},
        {
            "en": "Measures urea nitrogen, a normal byproduct left after your body breaks down protein, which the kidneys filter out.",
            "es": "Mide el nitrógeno ureico, un subproducto normal al digerir proteínas que los riñones filtran.",
            "hi": "यह प्रोटीन के पाचन से बनने वाले यूरिया नाइट्रोजन को मापता है, जिसे किडनी शरीर से बाहर निकालती है।",
        },
        {
            "en": ["How much water you drank before the test", "Dietary protein intake"],
            "es": ["Cuánta agua tomó antes del análisis", "Consumo de proteínas en la dieta"],
            "hi": ["जांच से पहले पिए गए पानी की मात्रा", "भोजन में प्रोटीन की मात्रा"],
        },
    ),
    _entry(
        "egfr",
        "kidney",
        ["egfr", "gfr", "estimated gfr", "egfrcr"],
        "mL/min/1.73m2",
        ">= 60",
        {"en": "Estimated GFR (eGFR)", "es": "Tasa de Filtración Glomerular (eGFR)", "hi": "eGFR (किडनी फिल्ट्रेशन दर)"},
        {
            "en": "Estimates how efficiently your kidneys are filtering blood per minute, calculated from creatinine and age.",
            "es": "Estima qué tan bien filtran la sangre sus riñones por minuto, calculado a partir de la creatinina y la edad.",
            "hi": "यह अनुमान लगाता है कि आपकी किडनी प्रति मिनट कितनी अच्छी तरह रक्त को छान रही है।",
        },
        {
            "en": ["Calculated estimate—depends directly on that day's creatinine and hydration"],
            "es": ["Es un cálculo estimado que depende de la creatinina y la hidratación de ese día"],
            "hi": ["यह एक अनुमानित गणना है जो उस दिन के क्रिएटिनिन और पानी के स्तर पर निर्भर करती है"],
        },
    ),
    _entry(
        "uric_acid",
        "kidney",
        ["uric acid", "urate", "serum uric acid"],
        "mg/dL",
        "3.5 - 7.2",
        {"en": "Uric Acid", "es": "Ácido Úrico", "hi": "यूरिक एसिड (Uric Acid)"},
        {
            "en": "Measures a natural waste substance formed when the body breaks down purines found in cells and certain foods.",
            "es": "Mide una sustancia natural formada cuando el cuerpo procesa purinas de las células y ciertos alimentos.",
            "hi": "यह एक प्राकृतिक अपशिष्ट पदार्थ है जो शरीर में प्यूरीन नामक तत्वों के टूटने पर बनता है।",
        },
        {
            "en": ["Hydration", "Recent intake of red meat, shellfish, fructose, or alcohol"],
            "es": ["Hidratación", "Consumo reciente de carnes rojas, mariscos o alcohol"],
            "hi": ["शरीर में पानी की मात्रा", "हाल का खान-पान"],
        },
    ),
    # --- Liver ---
    _entry(
        "alt",
        "liver",
        ["alt", "sgpt", "alanine aminotransferase", "alt (sgpt)"],
        "U/L",
        "7 - 45",
        {"en": "ALT (SGPT)", "es": "ALT (TGP / SGPT)", "hi": "ALT / SGPT (लिवर एंजाइम)"},
        {
            "en": "Measures an enzyme found mainly inside liver cells; small levels are normal in blood, while higher levels can happen when liver cells are irritated.",
            "es": "Mide una enzima presente principalmente en el hígado; niveles pequeños son normales y aumentos indican irritación celular.",
            "hi": "यह मुख्य रूप से लिवर की कोशिकाओं में पाया जाने वाला एंजाइम है; लिवर पर किसी दबाव या सूजन पर इसका स्तर बढ़ सकता है।",
        },
        {
            "en": ["Strenuous exercise in the prior 48 hours", "Recent medications, supplements, or alcohol", "Temporary viral illnesses"],
            "es": ["Ejercicio intenso en las últimas 48 horas", "Medicamentos, suplementos o alcohol recientes", "Infecciones virales pasajeras"],
            "hi": ["पिछले 48 घंटों में भारी व्यायाम", "हाल की दवाइयां, सप्लीमेंट या शराब", "अस्थायी वायरल संक्रमण"],
        },
    ),
    _entry(
        "ast",
        "liver",
        ["ast", "sgot", "aspartate aminotransferase", "ast (sgot)"],
        "U/L",
        "8 - 40",
        {"en": "AST (SGOT)", "es": "AST (TGO / SGOT)", "hi": "AST / SGOT (एंजाइम)"},
        {
            "en": "Measures an enzyme present in the liver as well as muscles and heart tissue.",
            "es": "Mide una enzima presente en el hígado, así como en los músculos y el corazón.",
            "hi": "यह लिवर के साथ-साथ मांसपेशियों और हृदय के ऊतकों में पाया जाने वाला एंजाइम है।",
        },
        {
            "en": ["Recent intense workouts or muscle soreness", "Medications or supplements"],
            "es": ["Ejercicio intenso o dolor muscular reciente", "Medicamentos o suplementos"],
            "hi": ["हाल का भारी व्यायाम या मांसपेशियों में खिंचाव", "दवाइयां या सप्लीमेंट"],
        },
    ),
    _entry(
        "alp",
        "liver",
        ["alp", "alkaline phosphatase", "alk phos"],
        "U/L",
        "40 - 130",
        {"en": "Alkaline Phosphatase (ALP)", "es": "Fosfatasa Alcalina (ALP)", "hi": "क्षारीय फॉस्फेटेज (ALP)"},
        {
            "en": "Measures an enzyme found mostly in the liver's bile ducts and in growing or remodeling bone.",
            "es": "Mide una enzima presente principalmente en los conductos biliares del hígado y en los huesos.",
            "hi": "यह मुख्य रूप से लिवर की पित्त नलिकाओं और हड्डियों में पाया जाने वाला एंजाइम है।",
        },
        {
            "en": ["Age and bone growth (higher in teenagers and pregnancy)", "Fasting vs. non-fasting"],
            "es": ["Edad y crecimiento óseo", "Ayuno o alimentación previa"],
            "hi": ["उम्र और हड्डियों का विकास", "खाली पेट या भोजन के बाद की जांच"],
        },
    ),
    _entry(
        "bilirubin",
        "liver",
        ["bilirubin", "total bilirubin", "bilirubin, total", "tbil"],
        "mg/dL",
        "0.2 - 1.2",
        {"en": "Total Bilirubin", "es": "Bilirrubina Total", "hi": "कुल बिलीरुबिन (Total Bilirubin)"},
        {
            "en": "Measures a yellow pigment formed naturally when old red blood cells break down and processed by the liver.",
            "es": "Mide un pigmento amarillo formado al reciclarse los glóbulos rojos viejos y procesado por el hígado.",
            "hi": "यह एक प्राकृतिक पीला पदार्थ है जो पुरानी लाल रक्त कोशिकाओं के टूटने पर बनता है और लिवर द्वारा प्रोसेस होता है।",
        },
        {
            "en": ["Fasting longer than usual can mildly raise bilirubin in some people", "Benign inherited variations like Gilbert's trait"],
            "es": ["Ayunos prolongados", "Variaciones benignas hereditarias"],
            "hi": ["अधिक समय तक खाली पेट रहना", "कुछ लोगों में सामान्य आनुवंशिक भिन्नता"],
        },
    ),
    _entry(
        "albumin",
        "liver",
        ["albumin", "serum albumin"],
        "g/dL",
        "3.5 - 5.0",
        {"en": "Albumin", "es": "Albúmina", "hi": "एल्ब्यूमिन (Albumin)"},
        {
            "en": "Measures the main protein made by the liver; it keeps fluid inside blood vessels and carries vitamins and hormones.",
            "es": "Mide la principal proteína producida por el hígado; ayuda a mantener el líquido en la sangre y transportar nutrientes.",
            "hi": "यह लिवर द्वारा बनाया जाने वाला मुख्य प्रोटीन है, जो रक्त नलिकाओं में तरल बनाए रखने और पोषक तत्व ले जाने में मदद करता है।",
        },
        {
            "en": ["Hydration level", "Overall nutrition and inflammation"],
            "es": ["Nivel de hidratación", "Nutrición general e inflamación"],
            "hi": ["शरीर में पानी का स्तर", "पोषण और सूजन की स्थिति"],
        },
    ),
    # --- Thyroid ---
    _entry(
        "tsh",
        "thyroid",
        ["tsh", "thyroid stimulating hormone", "thyrotropin"],
        "mIU/L",
        "0.40 - 4.50",
        {"en": "Thyroid-Stimulating Hormone (TSH)", "es": "Hormona Estimulante de la Tiroides (TSH)", "hi": "TSH (थायरॉइड हार्मोन)"},
        {
            "en": "Measures the signal sent by the pituitary gland telling your thyroid gland how fast or slow to work, regulating metabolism and energy.",
            "es": "Mide la señal de la hipófisis que regula la actividad de la tiroides, encargada del metabolismo y la energía.",
            "hi": "यह मस्तिष्क से थायरॉइड ग्रंथि को मिलने वाला संकेत है, जो शरीर की ऊर्जा और मेटाबॉलिज्म को नियंत्रित करता है।",
        },
        {
            "en": ["Time of day (TSH fluctuates naturally across 24 hours)", "Biotin supplements can interfere with some lab assays", "Recent illness or pregnancy"],
            "es": ["Hora del día", "Suplementos de biotina pueden alterar ciertos análisis", "Enfermedad reciente o embarazo"],
            "hi": ["दिन का समय (TSH दिन भर में थोड़ा बदलता रहता है)", "बायोटिन (Biotin) सप्लीमेंट कुछ मशीनों के परिणाम बदल सकते हैं", "हाल की बीमारी या गर्भावस्था"],
        },
    ),
    _entry(
        "free_t4",
        "thyroid",
        ["free t4", "ft4", "thyroxine, free", "t4 free"],
        "ng/dL",
        "0.8 - 1.8",
        {"en": "Free T4 (Thyroxine)", "es": "T4 Libre (Tiroxina)", "hi": "फ्री T4 (Free T4)"},
        {
            "en": "Measures the active, unbound form of the main hormone released by the thyroid gland.",
            "es": "Mide la forma libre y activa de la hormona principal producida por la tiroides.",
            "hi": "यह थायरॉइड ग्रंथि से निकलने वाले मुख्य हार्मोन के सक्रिय हिस्से को मापता है।",
        },
        {
            "en": ["Timing of thyroid medication relative to the blood draw", "Biotin supplements"],
            "es": ["Horario de medicación tiroidea respecto a la toma", "Suplementos de biotina"],
            "hi": ["जांच से पहले थायरॉइड की दवा लेने का समय", "बायोटिन सप्लीमेंट"],
        },
    ),
    _entry(
        "free_t3",
        "thyroid",
        ["free t3", "ft3", "triiodothyronine, free", "t3 free"],
        "pg/mL",
        "2.3 - 4.2",
        {"en": "Free T3", "es": "T3 Libre", "hi": "फ्री T3 (Free T3)"},
        {
            "en": "Measures the unbound form of T3, a fast-acting thyroid hormone that influences metabolism.",
            "es": "Mide la forma libre de T3, una hormona tiroidea activa relacionada con el metabolismo.",
            "hi": "यह T3 हार्मोन के सक्रिय हिस्से को मापता है जो मेटाबॉलिज्म को प्रभावित करता है।",
        },
        {
            "en": ["Interpreted alongside TSH and Free T4", "Recent acute illness"],
            "es": ["Se interpreta junto con TSH y T4 libre", "Enfermedad aguda reciente"],
            "hi": ["इसे TSH और Free T4 के साथ देखा जाता है", "हाल की बीमारी"],
        },
    ),
    # --- Vitamins & Iron ---
    _entry(
        "vitamin_d",
        "vitamins_iron",
        ["vitamin d", "25-oh vitamin d", "25-hydroxy vitamin d", "vit d", "vitamin d, 25-oh", "vitamin d total"],
        "ng/mL",
        "30 - 100",
        {"en": "Vitamin D (25-OH)", "es": "Vitamina D (25-OH)", "hi": "विटामिन D (25-OH)"},
        {
            "en": "Measures your body's stored Vitamin D, which helps absorb calcium for bones and supports muscle and immune health.",
            "es": "Mide la reserva de Vitamina D, que ayuda a absorber calcio para los huesos y apoya músculos e inmunidad.",
            "hi": "यह शरीर में जमा विटामिन D के स्तर को मापता है, जो हड्डियों, मांसपेशियों और प्रतिरक्षा के लिए आवश्यक है।",
        },
        {
            "en": ["Season and sunlight exposure", "Indoor work hours and sunscreen use", "Over-the-counter vitamin intake"],
            "es": ["Época del año y exposición solar", "Horas en interiores y uso de protector solar", "Suplementos vitamínicos"],
            "hi": ["मौसम और धूप में बिताया गया समय", "घर/ऑफिस के अंदर रहना", "विटामिन सप्लीमेंट का सेवन"],
        },
    ),
    _entry(
        "vitamin_b12",
        "vitamins_iron",
        ["vitamin b12", "b12", "cobalamin", "vit b12"],
        "pg/mL",
        "200 - 900",
        {"en": "Vitamin B12", "es": "Vitamina B12", "hi": "विटामिन B12"},
        {
            "en": "Measures Vitamin B12, a nutrient essential for healthy nerve signals, red blood cell formation, and energy metabolism.",
            "es": "Mide la vitamina B12, esencial para los nervios, los glóbulos rojos y el metabolismo energético.",
            "hi": "यह नसों के स्वास्थ्य, लाल रक्त कोशिकाओं के निर्माण और ऊर्जा के लिए जरूरी विटामिन B12 को मापता है।",
        },
        {
            "en": ["Dietary pattern (plant-based diets have less natural B12)", "Multivitamins or fortified foods", "Certain stomach or diabetes medicines"],
            "es": ["Tipo de alimentación", "Multivitamínicos o alimentos fortificados", "Ciertos medicamentos gástricos o para glucosa"],
            "hi": ["खान-पान (शाकाहारी भोजन में B12 कम होता है)", "मल्टीविटामिन", "कुछ नियमित दवाइयां"],
        },
    ),
    _entry(
        "ferritin",
        "vitamins_iron",
        ["ferritin", "serum ferritin"],
        "ng/mL",
        "30 - 300",
        {"en": "Ferritin", "es": "Ferritina", "hi": "फेरिटिन (Ferritin / आयरन भंडार)"},
        {
            "en": "Measures a protein that stores iron inside your cells, giving an idea of your body's iron reserves.",
            "es": "Mide la proteína que almacena hierro en las células, mostrando sus reservas de hierro.",
            "hi": "यह शरीर में आयरन (लौह तत्व) के जमा भंडार को दर्शाने वाले प्रोटीन को मापता है।",
        },
        {
            "en": ["Temporary inflammation or recent illness can raise ferritin even when iron stores aren't high", "Menstrual blood loss or blood donation"],
            "es": ["Inflamación temporal o infección reciente pueden elevarla", "Pérdida menstrual o donación de sangre"],
            "hi": ["हाल की सूजन या बुखार से यह अस्थायी रूप से बढ़ सकता है", "मासिक धर्म या रक्तदान"],
        },
    ),
    _entry(
        "iron",
        "vitamins_iron",
        ["iron", "serum iron", "iron, serum", "fe"],
        "ug/dL",
        "60 - 170",
        {"en": "Serum Iron", "es": "Hierro Sérico", "hi": "सीरम आयरन (Serum Iron)"},
        {
            "en": "Measures the amount of iron currently circulating in the liquid part of your blood.",
            "es": "Mide la cantidad de hierro circulando en la sangre en ese momento.",
            "hi": "यह जांच के समय रक्त में घूम रहे आयरन की मात्रा को मापता है।",
        },
        {
            "en": ["Fluctuates naturally throughout the day and after meals or iron supplements"],
            "es": ["Varía durante el día y tras comidas o suplementos"],
            "hi": ["दिन के समय और भोजन के अनुसार इसमें उतार-चढ़ाव होता है"],
        },
    ),
    _entry(
        "crp",
        "other",
        ["crp", "c-reactive protein", "hs-crp", "high sensitivity crp"],
        "mg/L",
        "< 3.0",
        {"en": "C-Reactive Protein (CRP)", "es": "Proteína C Reactiva (PCR/CRP)", "hi": "C-रिएक्टिव प्रोटीन (CRP)"},
        {
            "en": "Measures a general protein produced by the liver when there is inflammation somewhere in the body; it does not pinpoint a specific location or cause.",
            "es": "Mide una proteína general producida ante inflamación en el cuerpo; no señala una causa específica por sí sola.",
            "hi": "यह शरीर में कहीं भी सूजन होने पर लिवर द्वारा बनने वाला एक सामान्य प्रोटीन है; यह अकेले किसी एक बीमारी का पता नहीं बताता।",
        },
        {
            "en": ["Recent minor infection, injury, dental work, or strenuous exercise"],
            "es": ["Infección leve reciente, lesión o ejercicio intenso"],
            "hi": ["हाल का हल्का संक्रमण, चोट या भारी व्यायाम"],
        },
    ),
]


_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def _normalize_key(text: str) -> str:
    """Collapse non-alphanumeric characters into single lowercase spaces."""
    return _NON_ALNUM_RE.sub(" ", text.lower()).strip()


ALIAS_INDEX: Dict[str, dict] = {}
for _item in TESTS_DB:
    ALIAS_INDEX[_normalize_key(_item["canonical_id"])] = _item
    for _alias in _item["aliases"]:
        ALIAS_INDEX[_normalize_key(_alias)] = _item

# Pre-sorted descending by alias length so the first substring hit is the longest match.
_LONG_ALIASES_DESC: Tuple[Tuple[str, dict], ...] = tuple(
    sorted(
        ((alias_norm, entry) for alias_norm, entry in ALIAS_INDEX.items() if len(alias_norm) >= 4),
        key=lambda pair: len(pair[0]),
        reverse=True,
    )
)


@lru_cache(maxsize=512)
def lookup_test(test_name: str) -> Optional[dict]:
    """Find matching test entry by exact normalized name, alias, or safe substring match."""
    norm = _normalize_key(test_name)
    if not norm:
        return None
    if norm in ALIAS_INDEX:
        return ALIAS_INDEX[norm]

    # Try stripping parenthetical suffixes like "Glucose (Fasting)" -> "Glucose"
    if "(" in test_name:
        base = _normalize_key(test_name.split("(", 1)[0])
        if base in ALIAS_INDEX:
            return ALIAS_INDEX[base]

    # Match longest alias token (>= 4 chars to avoid false hits on 'k', 'ca', etc.)
    padded = f" {norm} "
    for alias_norm, entry in _LONG_ALIASES_DESC:
        if f" {alias_norm} " in padded:
            return entry
    return None


_CATALOG_BY_LANG: Dict[str, List[dict]] = {
    lang: [
        {
            "canonical_id": entry["canonical_id"],
            "name": entry["names"][lang],
            "english_name": entry["names"]["en"],
            "category": CATEGORY_NAMES[entry["category"]][lang],
            "default_unit": entry["default_unit"],
            "typical_range": entry["typical_range"],
        }
        for entry in TESTS_DB
    ]
    for lang in ("en", "es", "hi")
}


def get_autocomplete_catalog(language: str = "en") -> List[dict]:
    """Return precomputed lightweight catalog of common tests for UI autocomplete."""
    lang = language if language in _CATALOG_BY_LANG else "en"
    return _CATALOG_BY_LANG[lang]


SAMPLE_REPORTS: Dict[str, dict] = {
    "routine_blood_panel": {
        "id": "routine_blood_panel",
        "title": {
            "en": "Routine Annual Blood Panel (CBC + Lipids + Metabolic)",
            "es": "Panel Anual de Rutina (Biometría + Lípidos + Metabólico)",
            "hi": "वार्षिक सामान्य रक्त जांच (CBC + लिपिड + शुगर/किडनी)",
        },
        "report_date": "2026-11-18",
        "tests": [
            {"test_name": "Hemoglobin", "value": "13.4", "unit": "g/dL", "reference_range": "12.0 - 16.0"},
            {"test_name": "WBC Count", "value": "6.8", "unit": "10^3/uL", "reference_range": "4.0 - 10.5"},
            {"test_name": "Platelets", "value": "245", "unit": "10^3/uL", "reference_range": "150 - 400"},
            {"test_name": "Fasting Glucose", "value": "106", "unit": "mg/dL", "reference_range": "70 - 99"},
            {"test_name": "HbA1c", "value": "5.5", "unit": "%", "reference_range": "4.0 - 5.6"},
            {"test_name": "Total Cholesterol", "value": "214", "unit": "mg/dL", "reference_range": "< 200"},
            {"test_name": "LDL Cholesterol", "value": "138", "unit": "mg/dL", "reference_range": "< 100"},
            {"test_name": "HDL Cholesterol", "value": "52", "unit": "mg/dL", "reference_range": "> 40"},
            {"test_name": "Triglycerides", "value": "122", "unit": "mg/dL", "reference_range": "< 150"},
            {"test_name": "Creatinine", "value": "0.88", "unit": "mg/dL", "reference_range": "0.60 - 1.20"},
            {"test_name": "ALT (SGPT)", "value": "24", "unit": "U/L", "reference_range": "7 - 45"},
            {"test_name": "Vitamin D (25-OH)", "value": "21", "unit": "ng/mL", "reference_range": "30 - 100"},
        ],
    },
    "thyroid_energy_panel": {
        "id": "thyroid_energy_panel",
        "title": {
            "en": "Fatigue & Wellness Check (Thyroid, Iron & Vitamins)",
            "es": "Chequeo de Energía (Tiroides, Hierro y Vitaminas)",
            "hi": "थकान व पोषण जांच (थायरॉइड, आयरन व विटामिन)",
        },
        "report_date": "2026-11-28",
        "tests": [
            {"test_name": "TSH", "value": "5.20", "unit": "mIU/L", "reference_range": "0.40 - 4.50"},
            {"test_name": "Free T4", "value": "1.1", "unit": "ng/dL", "reference_range": "0.8 - 1.8"},
            {"test_name": "Ferritin", "value": "19", "unit": "ng/mL", "reference_range": "30 - 300"},
            {"test_name": "Hemoglobin", "value": "11.5", "unit": "g/dL", "reference_range": "12.0 - 16.0"},
            {"test_name": "Vitamin B12", "value": "340", "unit": "pg/mL", "reference_range": "200 - 900"},
            {"test_name": "Vitamin D (25-OH)", "value": "36", "unit": "ng/mL", "reference_range": "30 - 100"},
        ],
    },
    "comparison_pair": {
        "id": "comparison_pair",
        "earlier_label": "August 2026 Checkup",
        "earlier_date": "2026-08-10",
        "earlier_tests": [
            {"test_name": "Fasting Glucose", "value": "114", "unit": "mg/dL", "reference_range": "70 - 99"},
            {"test_name": "HbA1c", "value": "5.8", "unit": "%", "reference_range": "4.0 - 5.6"},
            {"test_name": "LDL Cholesterol", "value": "148", "unit": "mg/dL", "reference_range": "< 100"},
            {"test_name": "HDL Cholesterol", "value": "46", "unit": "mg/dL", "reference_range": "> 40"},
            {"test_name": "Triglycerides", "value": "168", "unit": "mg/dL", "reference_range": "< 150"},
            {"test_name": "Vitamin D (25-OH)", "value": "18", "unit": "ng/mL", "reference_range": "30 - 100"},
        ],
        "recent_label": "December 2026 Follow-up",
        "recent_date": "2026-12-02",
        "recent_tests": [
            {"test_name": "Fasting Glucose", "value": "101", "unit": "mg/dL", "reference_range": "70 - 99"},
            {"test_name": "HbA1c", "value": "5.5", "unit": "%", "reference_range": "4.0 - 5.6"},
            {"test_name": "LDL Cholesterol", "value": "122", "unit": "mg/dL", "reference_range": "< 100"},
            {"test_name": "HDL Cholesterol", "value": "52", "unit": "mg/dL", "reference_range": "> 40"},
            {"test_name": "Triglycerides", "value": "134", "unit": "mg/dL", "reference_range": "< 150"},
            {"test_name": "Vitamin D (25-OH)", "value": "34", "unit": "ng/mL", "reference_range": "30 - 100"},
        ],
    },
}
