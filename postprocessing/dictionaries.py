import re


# ============================================================
# Raw medical tests source
# ============================================================

MEDICAL_TESTS_RAW = {
    "cbc_complete_blood_count": [
        {
            "abbreviation": "RBC",
            "name_en": "Red Blood Cells",
            "name_ar": "كريات الدم الحمراء",
            "category": "Red Blood Cell Indices",
        },
        {
            "abbreviation": "HGB / Hb",
            "name_en": "Hemoglobin",
            "name_ar": "الهيموغلوبين",
            "category": "Red Blood Cell Indices",
        },
        {
            "abbreviation": "HCT / PCV",
            "name_en": "Hematocrit",
            "name_ar": "المكداس الدموي",
            "category": "Red Blood Cell Indices",
        },
        {
            "abbreviation": "MCV",
            "name_en": "Mean Corpuscular Volume",
            "name_ar": "متوسط حجم الكرية",
            "category": "Red Blood Cell Indices",
        },
        {
            "abbreviation": "MCH",
            "name_en": "Mean Corpuscular Hemoglobin",
            "name_ar": "متوسط هيموغلوبين الكرية",
            "category": "Red Blood Cell Indices",
        },
        {
            "abbreviation": "MCHC",
            "name_en": "Mean Corpuscular Hemoglobin Concentration",
            "name_ar": "التركيز الوسطي لهيموغلوبين الكرية",
            "category": "Red Blood Cell Indices",
        },
        {
            "abbreviation": "RDW-CV",
            "name_en": "Red Cell Distribution Width (Coefficient of Variation)",
            "name_ar": "عرض توزيع الكريات الحمراء (معامل الاختلاف)",
            "category": "Red Blood Cell Indices",
        },
        {
            "abbreviation": "RDW-SD",
            "name_en": "Red Cell Distribution Width (Standard Deviation)",
            "name_ar": "عرض توزيع الكريات الحمراء (الانحراف المعياري)",
            "category": "Red Blood Cell Indices",
        },
        {
            "abbreviation": "WBC",
            "name_en": "White Blood Cells / Leukocytes",
            "name_ar": "كريات الدم البيضاء",
            "category": "White Blood Cell Indices",
        },
        {
            "abbreviation": "NEUT%",
            "name_en": "Neutrophils Percentage",
            "name_ar": "نسبة الخلايا المتعادلة",
            "category": "White Blood Cell Indices",
        },
        {
            "abbreviation": "NEUT#",
            "name_en": "Absolute Neutrophil Count",
            "name_ar": "العدد المطلق للخلايا المتعادلة",
            "category": "White Blood Cell Indices",
        },
        {
            "abbreviation": "LYMPH%",
            "name_en": "Lymphocytes Percentage",
            "name_ar": "نسبة الخلايا الليمفاوية",
            "category": "White Blood Cell Indices",
        },
        {
            "abbreviation": "LYMPH#",
            "name_en": "Absolute Lymphocyte Count",
            "name_ar": "العدد المطلق للخلايا الليمفاوية",
            "category": "White Blood Cell Indices",
        },
        {
            "abbreviation": "MONO%",
            "name_en": "Monocytes Percentage",
            "name_ar": "نسبة الخلايا الوحيدة",
            "category": "White Blood Cell Indices",
        },
        {
            "abbreviation": "MONO#",
            "name_en": "Absolute Monocyte Count",
            "name_ar": "العدد المطلق للخلايا الوحيدة",
            "category": "White Blood Cell Indices",
        },
        {
            "abbreviation": "EO%",
            "name_en": "Eosinophils Percentage",
            "name_ar": "نسبة الخلايا الحمضية",
            "category": "White Blood Cell Indices",
        },
        {
            "abbreviation": "EO#",
            "name_en": "Absolute Eosinophil Count",
            "name_ar": "العدد المطلق للخلايا الحمضية",
            "category": "White Blood Cell Indices",
        },
        {
            "abbreviation": "BASO%",
            "name_en": "Basophils Percentage",
            "name_ar": "نسبة الخلايا القاعدية",
            "category": "White Blood Cell Indices",
        },
        {
            "abbreviation": "BASO#",
            "name_en": "Absolute Basophil Count",
            "name_ar": "العدد المطلق للخلايا القاعدية",
            "category": "White Blood Cell Indices",
        },
        {
            "abbreviation": "IG%",
            "name_en": "Immature Granulocytes Percentage",
            "name_ar": "نسبة المحببات غير الناضجة",
            "category": "White Blood Cell Indices",
        },
        {
            "abbreviation": "PLT",
            "name_en": "Platelets",
            "name_ar": "الصفائح الدموية",
            "category": "Platelet Indices",
        },
        {
            "abbreviation": "MPV",
            "name_en": "Mean Platelet Volume",
            "name_ar": "متوسط حجم الصفائح",
            "category": "Platelet Indices",
        },
        {
            "abbreviation": "PDW",
            "name_en": "Platelet Distribution Width",
            "name_ar": "عرض توزيع الصفائح",
            "category": "Platelet Indices",
        },
        {
            "abbreviation": "PCT",
            "name_en": "Plateletcrit",
            "name_ar": "المكداس الصفيحي",
            "category": "Platelet Indices",
        },
        {
            "abbreviation": "P-LCR",
            "name_en": "Platelet Larger Cell Ratio",
            "name_ar": "نسبة الخلايا الصفيحية الكبيرة",
            "category": "Platelet Indices",
        },
        {
            "abbreviation": "RET%",
            "name_en": "Reticulocyte Percentage",
            "name_ar": "نسبة الخلايا الشبكية",
            "category": "Additional Hematology",
        },
    ],

    "diabetes_mellitus_panel": [
        {
            "abbreviation": "FBS / FBG",
            "name_en": "Fasting Blood Sugar",
            "name_ar": "سكر الدم الصائم",
            "category": "Glucose Measurements",
        },
        {
            "abbreviation": "RBS",
            "name_en": "Random Blood Sugar",
            "name_ar": "سكر الدم العشوائي",
            "category": "Glucose Measurements",
        },
        {
            "abbreviation": "PPBS",
            "name_en": "Postprandial Blood Sugar (2 hours)",
            "name_ar": "سكر الدم بعد الأكل بساعتين",
            "category": "Glucose Measurements",
        },
        {
            "abbreviation": "HbA1c",
            "name_en": "Glycated Hemoglobin",
            "name_ar": "السكر التراكمي",
            "category": "Long-term Glycemic Control",
        },
        {
            "abbreviation": "eAG",
            "name_en": "Estimated Average Glucose",
            "name_ar": "متوسط الجلوكوز المقدر",
            "category": "Long-term Glycemic Control",
        },
        {
            "abbreviation": "Fructosamine",
            "name_en": "Fructosamine",
            "name_ar": "الفركتوزامين",
            "category": "Short-term Glycemic Control",
        },
        {
            "abbreviation": "Fasting Insulin",
            "name_en": "Fasting Insulin",
            "name_ar": "الإنسولين الصائم",
            "category": "Insulin & Pancreatic Function",
        },
        {
            "abbreviation": "C-Peptide",
            "name_en": "C-Peptide",
            "name_ar": "الببتيد سي",
            "category": "Insulin & Pancreatic Function",
        },
        {
            "abbreviation": "HOMA-IR",
            "name_en": "Homeostatic Model Assessment for Insulin Resistance",
            "name_ar": "مؤشر مقاومة الإنسولين",
            "category": "Calculated Indices",
        },
        {
            "abbreviation": "GAD65",
            "name_en": "Glutamic Acid Decarboxylase Autoantibodies",
            "name_ar": "الأجسام المضادة لإنزيم غلوتامات ديكاربوكسيلاز",
            "category": "Diabetes Autoantibodies",
        },
        {
            "abbreviation": "ICA",
            "name_en": "Islet Cell Antibodies",
            "name_ar": "الأجسام المضادة لخلايا جزر لانغرهانس",
            "category": "Diabetes Autoantibodies",
        },
    ],

    "renal_kidney_function": [
        {
            "abbreviation": "SCr / Cr",
            "name_en": "Serum Creatinine",
            "name_ar": "كرياتينين الدم",
            "category": "Waste Products",
        },
        {
            "abbreviation": "BUN",
            "name_en": "Blood Urea Nitrogen",
            "name_ar": "نيتروجين اليوريا في الدم",
            "category": "Waste Products",
        },
        {
            "abbreviation": "Urea",
            "name_en": "Serum Urea",
            "name_ar": "اليوريا في الدم",
            "category": "Waste Products",
        },
        {
            "abbreviation": "UA",
            "name_en": "Uric Acid",
            "name_ar": "حمض اليوريك / حمض البول",
            "category": "Waste Products",
        },
        {
            "abbreviation": "eGFR",
            "name_en": "Estimated Glomerular Filtration Rate",
            "name_ar": "معدل الترشيح الكبيبي المقدر",
            "category": "Kidney Filtration Indicators",
        },
        {
            "abbreviation": "Cystatin C",
            "name_en": "Cystatin C",
            "name_ar": "سيستاتين سي",
            "category": "Kidney Filtration Indicators",
        },
        {
            "abbreviation": "BUN/Cr Ratio",
            "name_en": "BUN to Creatinine Ratio",
            "name_ar": "نسبة اليوريا إلى الكرياتينين",
            "category": "Calculated Ratios",
        },
        {
            "abbreviation": "TP",
            "name_en": "Total Protein",
            "name_ar": "البروتين الكلي",
            "category": "Proteins",
        },
        {
            "abbreviation": "ALB",
            "name_en": "Serum Albumin",
            "name_ar": "الألبومين",
            "category": "Proteins",
        },
        {
            "abbreviation": "GLB",
            "name_en": "Globulin",
            "name_ar": "الجلوبيولين",
            "category": "Proteins",
        },
        {
            "abbreviation": "A/G Ratio",
            "name_en": "Albumin/Globulin Ratio",
            "name_ar": "نسبة الألبومين إلى الجلوبيولين",
            "category": "Proteins",
        },
        {
            "abbreviation": "Na+",
            "name_en": "Sodium",
            "name_ar": "الصوديوم",
            "category": "Electrolytes",
        },
        {
            "abbreviation": "K+",
            "name_en": "Potassium",
            "name_ar": "البوتاسيوم",
            "category": "Electrolytes",
        },
        {
            "abbreviation": "Cl-",
            "name_en": "Chloride",
            "name_ar": "الكلوريد",
            "category": "Electrolytes",
        },
        {
            "abbreviation": "HCO3- / CO2",
            "name_en": "Bicarbonate / Carbon Dioxide",
            "name_ar": "البيكربونات",
            "category": "Electrolytes",
        },
        {
            "abbreviation": "tCa",
            "name_en": "Total Calcium",
            "name_ar": "الكالسيوم الكلي",
            "category": "Minerals",
        },
        {
            "abbreviation": "iCa",
            "name_en": "Ionized Calcium",
            "name_ar": "الكالسيوم المتأين",
            "category": "Minerals",
        },
        {
            "abbreviation": "PO4",
            "name_en": "Phosphorus / Phosphate",
            "name_ar": "الفسفور",
            "category": "Minerals",
        },
        {
            "abbreviation": "Mg",
            "name_en": "Magnesium",
            "name_ar": "المغنيسيوم",
            "category": "Minerals",
        },
    ],
}


# ============================================================
# Units dictionary
# ============================================================

UNIT_DICTIONARY = {
    "g/dL": [
        "g/dl",
        "g / dl",
        "g/dI",
        "gldl",
        "gm/dl",
        "g %",
    ],
    "mg/dL": [
        "mg/dl",
        "mg / dl",
        "mg/dI",
        "mgldl",
        "mg%",
    ],
    "10^3/uL": [
        "10^3/ul",
        "10 3/ul",
        "x10^3/ul",
        "x10 3 ul",
        "10*3/ul",
        "k/ul",
        "thousand/ul",
    ],
    "10^6/uL": [
        "10^6/ul",
        "10 6/ul",
        "x10^6/ul",
        "x10 6 ul",
        "m/ul",
        "million/ul",
    ],
    "%": [
        "%",
        "percent",
        "percentage",
    ],
    "fL": [
        "fl",
        "f l",
    ],
    "pg": [
        "pg",
    ],
    "U/L": [
        "u/l",
        "u / l",
        "iu/l",
        "iu / l",
    ],
    "mmol/L": [
        "mmol/l",
        "mmol / l",
    ],
    "umol/L": [
        "umol/l",
        "µmol/l",
        "μmol/l",
        "umol / l",
    ],
    "mEq/L": [
        "meq/l",
        "meq / l",
        "meql",
    ],
    "ng/mL": [
        "ng/ml",
        "ng / ml",
    ],
    "uIU/mL": [
        "uiu/ml",
        "uiu / ml",
        "µiu/ml",
        "μiu/ml",
        "micro iu/ml",
    ],
}


# ============================================================
# Helpers to build aliases
# ============================================================

def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None

    value = str(value).strip()
    value = re.sub(r"\s+", " ", value)

    return value if value else None


def _split_abbreviations(abbreviation: str | None) -> list[str]:
    """
    Split abbreviations like:
    - HGB / Hb
    - HCT / PCV
    - SCr / Cr
    - BUN/Cr Ratio

    Without destroying useful expressions.
    """

    abbreviation = _clean_text(abbreviation)

    if not abbreviation:
        return []

    parts = []

    # Keep the full expression
    parts.append(abbreviation)

    # Split only if slash is used as separator with spaces or clear multiple abbreviations
    for part in re.split(r"\s*/\s*", abbreviation):
        part = _clean_text(part)
        if part:
            parts.append(part)

    return parts


def _english_name_aliases(name_en: str | None) -> list[str]:
    """
    Generate aliases from English name.

    Example:
    White Blood Cells / Leukocytes
    =>
    White Blood Cells
    Leukocytes
    White Blood Cells / Leukocytes
    """

    name_en = _clean_text(name_en)

    if not name_en:
        return []

    aliases = [name_en]

    for part in re.split(r"\s*/\s*", name_en):
        part = _clean_text(part)
        if part:
            aliases.append(part)

    # Remove text inside parentheses as another alias
    without_parentheses = re.sub(r"\s*\([^)]*\)", "", name_en).strip()
    if without_parentheses and without_parentheses != name_en:
        aliases.append(without_parentheses)

    return aliases


def _arabic_name_aliases(name_ar: str | None) -> list[str]:
    name_ar = _clean_text(name_ar)

    if not name_ar:
        return []

    aliases = [name_ar]

    for part in re.split(r"\s*/\s*", name_ar):
        part = _clean_text(part)
        if part:
            aliases.append(part)

    return aliases


def _dedupe_keep_order(values: list[str]) -> list[str]:
    seen = set()
    result = []

    for value in values:
        value = _clean_text(value)

        if not value:
            continue

        key = value.lower()

        if key in seen:
            continue

        seen.add(key)
        result.append(value)

    return result


def build_lab_test_dictionary() -> dict[str, list[str]]:
    """
    Build LAB_TEST_DICTIONARY from MEDICAL_TESTS_RAW.

    Key:
    - canonical name_en

    Values:
    - abbreviation aliases
    - English aliases
    - Arabic aliases
    - common manually-added OCR aliases
    """

    dictionary: dict[str, list[str]] = {}

    for group_items in MEDICAL_TESTS_RAW.values():
        for item in group_items:
            canonical_name = item["name_en"]

            aliases = []
            aliases.extend(_split_abbreviations(item.get("abbreviation")))
            aliases.extend(_english_name_aliases(item.get("name_en")))
            aliases.extend(_arabic_name_aliases(item.get("name_ar")))

            dictionary[canonical_name] = _dedupe_keep_order(aliases)

    # Manual aliases for common OCR/lab variations
    dictionary.setdefault("Hemoglobin", []).extend([
        "HGB",
        "Hb",
        "HB",
        "Haemoglobin",
        "Hemoglobln",
        "خضاب",
    ])

    dictionary.setdefault("Red Blood Cells", []).extend([
        "RBCs",
        "Red Blood Cell",
        "Erythrocytes",
        "Erythrocyte Count",
        "الكريات الحمراء",
    ])

    dictionary.setdefault("White Blood Cells / Leukocytes", []).extend([
        "WBCs",
        "White Blood Cell",
        "Leucocytes",
        "Leukocyte Count",
        "الكريات البيضاء",
    ])

    dictionary.setdefault("Platelets", []).extend([
        "Platelet Count",
        "Thrombocytes",
        "صفائح",
        "الصفيحات",
    ])

    dictionary.setdefault("Fasting Blood Sugar", []).extend([
        "Fasting Glucose",
        "Blood Glucose Fasting",
        "Glucose Fasting",
        "FBS",
        "FBG",
    ])

    dictionary.setdefault("Random Blood Sugar", []).extend([
        "Random Glucose",
        "Blood Glucose Random",
        "RBS",
    ])

    dictionary.setdefault("Glycated Hemoglobin", []).extend([
        "HbA1C",
        "HBA1C",
        "A1C",
        "Glycosylated Hemoglobin",
    ])

    dictionary.setdefault("Serum Creatinine", []).extend([
        "Creatinine",
        "Creat",
        "Cr",
        "SCr",
        "كرياتينين",
    ])

    dictionary.setdefault("Serum Urea", []).extend([
        "Urea",
        "Blood Urea",
        "يوريا",
    ])

    dictionary.setdefault("Blood Urea Nitrogen", []).extend([
        "BUN",
    ])

    dictionary.setdefault("Uric Acid", []).extend([
        "UA",
        "Urate",
        "حمض البول",
    ])

    dictionary.setdefault("Sodium", []).extend([
        "Na",
        "Na+",
        "Serum Sodium",
    ])

    dictionary.setdefault("Potassium", []).extend([
        "K",
        "K+",
        "Serum Potassium",
    ])

    dictionary.setdefault("Chloride", []).extend([
        "Cl",
        "Cl-",
        "Serum Chloride",
    ])

    dictionary.setdefault("Bicarbonate / Carbon Dioxide", []).extend([
        "HCO3",
        "HCO3-",
        "CO2",
        "Carbon Dioxide",
        "Bicarbonate",
    ])

    dictionary.setdefault("Total Calcium", []).extend([
        "Calcium",
        "Ca",
        "tCa",
    ])

    dictionary.setdefault("Ionized Calcium", []).extend([
        "iCa",
        "Ionized Ca",
    ])

    dictionary.setdefault("Phosphorus / Phosphate", []).extend([
        "Phosphorus",
        "Phosphate",
        "PO4",
        "Phos",
    ])

    # Final dedupe after manual aliases
    for key, aliases in dictionary.items():
        dictionary[key] = _dedupe_keep_order(aliases)

    return dictionary


LAB_TEST_DICTIONARY = build_lab_test_dictionary()


# Optional metadata if you need category later
LAB_TEST_METADATA = {
    item["name_en"]: {
        "abbreviation": item["abbreviation"],
        "name_ar": item["name_ar"],
        "category": item["category"],
        "panel": panel_key,
    }
    for panel_key, items in MEDICAL_TESTS_RAW.items()
    for item in items
}