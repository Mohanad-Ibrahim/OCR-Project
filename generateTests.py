import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, features
import random
from fpdf import FPDF
import arabic_reshaper
from bidi.algorithm import get_display
import os
import re

# ============================================================
# 1) DATA
# ============================================================

TESTS_DATA_EN = [
    ("Hemogin (Hb)", "13.5", "g/dL", "13.0 - 17.0"),
    ("Red ood Cells (RBC)", "4.8", "x10^6/uL", "4.5 - 5.5"),
    ("White Blood lls (WBC)", "7.2", "x10^3/uL", "4.0 - 11.0"),
    ("Platets (PLT)", "210", "x10^3/uL", "150 - 400"),
    ("Fting Blood Sugar", "105", "mg/dL", "70 - 100"),
    ("HbA1c", "5.8", "%", "< 5.7"),
    ("Sem Ceatinine", "0.9", "mg/dL", "0.7 - 1.3"),
    ("Blod Urea Niogen", "15", "mg/dL", "7 - 20"),
]

TESTS_DATA_AR = [
    ("الهيموغلوبين (Hb)", "13.5", "g/dL", "13.0 - 17.0"),
    ("كريات الدم الحمراء (RBC)", "4.8", "x10^6/uL", "4.5 - 5.5"),
    ("كريات الدم البيضاء (WBC)", "7.2", "x10^3/uL", "4.0 - 11.0"),
    ("الصفائح الدموية (PLT)", "210", "x10^3/uL", "150 - 400"),
    ("سكر الدم الصائم", "105", "mg/dL", "70 - 100"),
    ("السكر التراكمي (HbA1c)", "5.8", "%", "< 5.7"),
    ("الكرياتينين في الدم", "0.9", "mg/dL", "0.7 - 1.3"),
    ("نيتروجين اليوريا", "15", "mg/dL", "7 - 20"),
]

# ============================================================
# 2) FONT CONFIG
# ============================================================

FONT_CANDIDATES = [
    "fonts/NotoNaskhArabic-Regular.ttf",
    "fonts/Amiri-Regular.ttf",
    "fonts/Cairo-Regular.ttf",
    "C:\\Windows\\Fonts\\tahoma.ttf",
    "C:\\Windows\\Fonts\\arial.ttf",
    "arial.ttf",
]


def find_font_path():
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            return path
    return None


FONT_PATH = find_font_path()

# إذا كانت Pillow تدعم libraqm فهذا أفضل حل للعربية.
# عندها لا نستخدم arabic_reshaper + bidi للصور، بل نرسم النص الأصلي مع direction="rtl".
PILLOW_HAS_RAQM = bool(features.check("raqm"))

ARABIC_RE = re.compile(r"[\u0600-\u06FF]")


def contains_arabic(text):
    return bool(ARABIC_RE.search(str(text)))


# ============================================================
# 3) TEXT HELPERS FOR PILLOW IMAGES
# ============================================================

def shape_arabic_for_legacy_engines(text):
    """
    يستخدم فقط عندما لا تدعم Pillow اتجاه RTL.
    """
    text = str(text)
    if not contains_arabic(text):
        return text

    reshaped = arabic_reshaper.reshape(text)
    return get_display(reshaped)


def prepare_text_for_image(text):
    """
    مهم:
    - إذا Pillow تدعم RAQM، لا نقلب النص ولا نشبكه يدويًا.
    - إذا لا تدعم RAQM، نستخدم arabic_reshaper + bidi.
    """
    text = str(text)

    if not contains_arabic(text):
        return text

    if PILLOW_HAS_RAQM:
        return text

    return shape_arabic_for_legacy_engines(text)


def get_text_direction(text):
    """
    direction='rtl' يعمل فقط مع libraqm.
    """
    if PILLOW_HAS_RAQM and contains_arabic(text):
        return "rtl"
    return None


def text_size(draw, text, font):
    prepared = prepare_text_for_image(text)
    direction = get_text_direction(text)

    try:
        bbox = draw.textbbox((0, 0), prepared, font=font, direction=direction)
        return bbox[2] - bbox[0], bbox[3] - bbox[1]
    except TypeError:
        bbox = draw.textbbox((0, 0), prepared, font=font)
        return bbox[2] - bbox[0], bbox[3] - bbox[1]
    except Exception:
        return int(draw.textlength(prepared, font=font)), font.size


def draw_text_left(draw, x, y, text, font, fill=(0, 0, 0)):
    prepared = prepare_text_for_image(text)
    direction = get_text_direction(text)

    try:
        draw.text((x, y), prepared, fill=fill, font=font, direction=direction)
    except TypeError:
        draw.text((x, y), prepared, fill=fill, font=font)


def draw_text_right(draw, right_x, y, text, font, fill=(0, 0, 0)):
    prepared = prepare_text_for_image(text)
    direction = get_text_direction(text)

    # مع RAQM نستخدم anchor="ra" أي right ascender، وهذا يعطي محاذاة يمين حقيقية.
    if PILLOW_HAS_RAQM and contains_arabic(text):
        try:
            draw.text((right_x, y), prepared, fill=fill, font=font, direction="rtl", anchor="ra")
            return
        except Exception:
            pass

    # fallback
    w, _ = text_size(draw, text, font)
    draw.text((right_x - w, y), prepared, fill=fill, font=font)


def draw_text_center(draw, center_x, y, text, font, fill=(0, 0, 0)):
    prepared = prepare_text_for_image(text)
    direction = get_text_direction(text)
    w, _ = text_size(draw, text, font)

    try:
        draw.text((center_x - w / 2, y), prepared, fill=fill, font=font, direction=direction)
    except TypeError:
        draw.text((center_x - w / 2, y), prepared, fill=fill, font=font)


# ============================================================
# 4) TEXT HELPER FOR PDF
# ============================================================

def prepare_text_for_pdf(text):
    """
    fpdf البسيط لا يدعم العربية مثل Pillow مع RAQM.
    لذلك للـ PDF نستخدم reshaper + bidi.
    """
    text = str(text)

    if not contains_arabic(text):
        return text

    reshaped = arabic_reshaper.reshape(text)
    return get_display(reshaped)


# ============================================================
# 5) IMAGE REPORT
# ============================================================

def load_fonts():
    if FONT_PATH is None:
        print("تحذير: لم يتم العثور على خط عربي مناسب.")
        return ImageFont.load_default(), ImageFont.load_default(), ImageFont.load_default()

    try:
        title_font = ImageFont.truetype(FONT_PATH, 36)
        header_font = ImageFont.truetype(FONT_PATH, 22)
        text_font = ImageFont.truetype(FONT_PATH, 20)
        return title_font, header_font, text_font
    except IOError:
        print(f"خطأ: لم يتم تحميل الخط من: {FONT_PATH}")
        return ImageFont.load_default(), ImageFont.load_default(), ImageFont.load_default()


def generate_base_report_image(lang="en", data=None):
    if data is None:
        data = TESTS_DATA_AR if lang == "ar" else TESTS_DATA_EN

    is_ar = lang == "ar"

    img = Image.new("RGB", (800, 1100), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)

    title_font, header_font, text_font = load_fonts()

    page_left = 50
    page_right = 750
    page_center = 400

    # Header
    title = "تقرير التحاليل المخبرية" if is_ar else "LABORATORY REPORT"
    draw_text_center(draw, page_center, 50, title, title_font)

    draw.line((page_left, 100, page_right, 100), fill=(0, 0, 0), width=3)

    # Patient data
    patient_text = "اسم المريض: محمد أحمد" if is_ar else "Patient Name: John Doe"
    date_text = "التاريخ: 25-10-2023" if is_ar else "Date: 2023-10-25"

    if is_ar:
        draw_text_right(draw, page_right, 120, patient_text, text_font)
        draw_text_right(draw, page_right, 150, date_text, text_font)
    else:
        draw_text_left(draw, page_left, 120, patient_text, text_font)
        draw_text_left(draw, page_left, 150, date_text, text_font)

    draw.line((page_left, 190, page_right, 190), fill=(0, 0, 0), width=2)

    y_header = 210
    y_line = 240

    if is_ar:
        # حدود يمين للأعمدة العربية
        col_test_right = 740
        col_result_right = 510
        col_unit_right = 400
        col_ref_right = 230

        draw_text_right(draw, col_test_right, y_header, "اسم التحليل", header_font)
        draw_text_right(draw, col_result_right, y_header, "النتيجة", header_font)
        draw_text_right(draw, col_unit_right, y_header, "الوحدة", header_font)
        draw_text_right(draw, col_ref_right, y_header, "المعدل الطبيعي", header_font)
    else:
        draw_text_left(draw, 50, y_header, "Test Name", header_font)
        draw_text_left(draw, 350, y_header, "Result", header_font)
        draw_text_left(draw, 450, y_header, "Unit", header_font)
        draw_text_left(draw, 550, y_header, "Reference Range", header_font)

    draw.line((page_left, y_line, page_right, y_line), fill=(0, 0, 0), width=1)

    y_offset = 260

    for test_name, result, unit, ref_range in data:
        if is_ar:
            draw_text_right(draw, col_test_right, y_offset, test_name, text_font)
            draw_text_right(draw, col_result_right, y_offset, result, text_font)
            draw_text_right(draw, col_unit_right, y_offset, unit, text_font)
            draw_text_right(draw, col_ref_right, y_offset, ref_range, text_font)
        else:
            draw_text_left(draw, 50, y_offset, test_name, text_font)
            draw_text_left(draw, 350, y_offset, result, text_font)
            draw_text_left(draw, 450, y_offset, unit, text_font)
            draw_text_left(draw, 550, y_offset, ref_range, text_font)

        y_offset += 40

    return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


# ============================================================
# 6) PDF REPORT
# ============================================================

def add_custom_pdf_font(pdf):
    if FONT_PATH is None:
        return "Helvetica"

    try:
        pdf.add_font("CustomFont", "", FONT_PATH)
        pdf.add_font("CustomFont", "B", FONT_PATH)
        return "CustomFont"
    except Exception as e:
        print(f"فشل تحميل الخط للـ PDF: {e}")
        return "Helvetica"


def generate_native_text_pdf(filename, lang="en", data=None):
    if data is None:
        data = TESTS_DATA_AR if lang == "ar" else TESTS_DATA_EN

    is_ar = lang == "ar"

    pdf = FPDF()
    pdf.add_page()

    font_name = add_custom_pdf_font(pdf)

    pdf.set_font(font_name, "B", 16)
    title = "تقرير التحاليل المخبرية" if is_ar else "LABORATORY REPORT"
    pdf.cell(0, 10, prepare_text_for_pdf(title), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)

    pdf.set_font(font_name, "", 12)

    patient_text = "اسم المريض: محمد أحمد" if is_ar else "Patient Name: John Doe"
    date_text = "التاريخ: 25-10-2023" if is_ar else "Date: 2023-10-25"

    pdf.cell(0, 8, prepare_text_for_pdf(patient_text), new_x="LMARGIN", new_y="NEXT", align="R" if is_ar else "L")
    pdf.cell(0, 8, prepare_text_for_pdf(date_text), new_x="LMARGIN", new_y="NEXT", align="R" if is_ar else "L")

    pdf.line(10, 40, 200, 40)
    pdf.ln(10)

    pdf.set_font(font_name, "B", 10)

    h_test = "اسم التحليل" if is_ar else "Test Name"
    h_result = "النتيجة" if is_ar else "Result"
    h_unit = "الوحدة" if is_ar else "Unit"
    h_ref = "المعدل الطبيعي" if is_ar else "Reference Range"

    if not is_ar:
        pdf.cell(60, 10, h_test, border=1)
        pdf.cell(30, 10, h_result, border=1, align="C")
        pdf.cell(40, 10, h_unit, border=1, align="C")
        pdf.cell(60, 10, h_ref, border=1, align="C", new_x="LMARGIN", new_y="NEXT")
    else:
        pdf.cell(60, 10, prepare_text_for_pdf(h_ref), border=1, align="C")
        pdf.cell(40, 10, prepare_text_for_pdf(h_unit), border=1, align="C")
        pdf.cell(30, 10, prepare_text_for_pdf(h_result), border=1, align="C")
        pdf.cell(60, 10, prepare_text_for_pdf(h_test), border=1, align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font(font_name, "", 10)

    for test_name, result, unit, ref_range in data:
        if not is_ar:
            pdf.cell(60, 10, test_name, border=1)
            pdf.cell(30, 10, result, border=1, align="C")
            pdf.cell(40, 10, unit, border=1, align="C")
            pdf.cell(60, 10, ref_range, border=1, align="C", new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.cell(60, 10, prepare_text_for_pdf(ref_range), border=1, align="C")
            pdf.cell(40, 10, prepare_text_for_pdf(unit), border=1, align="C")
            pdf.cell(30, 10, prepare_text_for_pdf(result), border=1, align="C")
            pdf.cell(60, 10, prepare_text_for_pdf(test_name), border=1, align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.output(filename)


# ============================================================
# 7) CAMERA DISTORTIONS
# ============================================================

def apply_camera_distortions(image):
    h, w = image.shape[:2]

    pts1 = np.float32([[0, 0], [w, 0], [0, h], [w, h]])

    pad = 20
    pts2 = np.float32([
        [random.randint(0, pad), random.randint(0, pad)],
        [w - random.randint(0, pad), random.randint(0, pad)],
        [random.randint(0, pad), h - random.randint(0, pad)],
        [w - random.randint(0, pad), h - random.randint(0, pad)],
    ])

    matrix = cv2.getPerspectiveTransform(pts1, pts2)
    warped_img = cv2.warpPerspective(image, matrix, (w, h), borderValue=(220, 220, 220))

    center_x = random.randint(w // 3, 2 * w // 3)
    center_y = random.randint(h // 3, 2 * h // 3)
    radius = max(h, w)

    yy, xx = np.indices((h, w))
    distance = np.sqrt((yy - center_y) ** 2 + (xx - center_x) ** 2)
    shadow_mask = np.maximum(0.6, 1.0 - (distance / radius)).astype(np.float32)

    hsv = cv2.cvtColor(warped_img, cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv[:, :, 2] = hsv[:, :, 2] * shadow_mask
    hsv[:, :, 2] = np.clip(hsv[:, :, 2], 0, 255)

    shadowed_img = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)
    blurred_img = cv2.GaussianBlur(shadowed_img, (3, 3), 0)

    noise = np.random.normal(0, 5, blurred_img.shape).astype(np.float32)
    noisy_img = cv2.add(blurred_img.astype(np.float32), noise)

    return np.clip(noisy_img, 0, 255).astype(np.uint8)


# ============================================================
# 8) SAVE HELPERS
# ============================================================

def save_image_as_pdf(image_array, filename):
    rgb_image = cv2.cvtColor(image_array, cv2.COLOR_BGR2RGB)
    pil_img = Image.fromarray(rgb_image)
    pil_img.save(filename, "PDF", resolution=100.0)


def generate_pipeline_for_language(lang, data, prefix):
    print(f"--- بدء توليد البيانات للغة: {lang.upper()} ---")

    clean_image = generate_base_report_image(lang, data)
    distorted_image = apply_camera_distortions(clean_image)

    clean_image_path = f"{prefix}_0_clean_image.jpg"
    distorted_image_path = f"{prefix}_1_distorted_image.jpg"
    native_pdf_path = f"{prefix}_2_native_text.pdf"
    image_pdf_path = f"{prefix}_3_image_based.pdf"

    cv2.imwrite(clean_image_path, clean_image)
    print(f"تم الحفظ: {clean_image_path}")

    cv2.imwrite(distorted_image_path, distorted_image)
    print(f"تم الحفظ: {distorted_image_path}")

    generate_native_text_pdf(native_pdf_path, lang, data)
    print(f"تم الحفظ: {native_pdf_path}")

    save_image_as_pdf(distorted_image, image_pdf_path)
    print(f"تم الحفظ: {image_pdf_path}")

    print("------------------------------------------\n")


# ============================================================
# 9) MAIN
# ============================================================

if __name__ == "__main__":
    print(f"الخط المستخدم: {FONT_PATH if FONT_PATH else 'Default PIL Font'}")
    print(f"Pillow RAQM support: {PILLOW_HAS_RAQM}")
    print()
    print("تأكد من تثبيت المكتبات:")
    print("pip install opencv-python numpy pillow fpdf2 arabic-reshaper python-bidi")
    print()

    generate_pipeline_for_language("en", TESTS_DATA_EN, "EN")
    generate_pipeline_for_language("ar", TESTS_DATA_AR, "AR")

    print("اكتملت العملية بنجاح.")
