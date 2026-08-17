from pathlib import Path

import cv2
import numpy as np


def save_image(output_dir: Path, name: str, image):
    """Save a single explicitly requested image."""
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / name
    if not cv2.imwrite(str(output_path), image):
        raise RuntimeError(f"Cannot save image: {output_path}")
    return output_path

OCR_MAX_SIDE = 4000


def resize_to_max_side(image, max_side: int = OCR_MAX_SIDE):
    """Resize an OCR working image proportionally when either side exceeds Paddle's limit."""
    height, width = image.shape[:2]
    largest_side = max(height, width)
    if largest_side <= max_side:
        return image

    scale = max_side / float(largest_side)
    target_width = max(1, int(round(width * scale)))
    target_height = max(1, int(round(height * scale)))
    print(
        f"OCR working image {width}x{height} exceeds {max_side}px; "
        f"resizing to {target_width}x{target_height}."
    )
    return cv2.resize(image, (target_width, target_height), interpolation=cv2.INTER_AREA)


def order_points(points):
    """
    Arrange 4 points in this order:
    top-left, top-right, bottom-right, bottom-left
    """
    rect = np.zeros((4, 2), dtype="float32")

    s = points.sum(axis=1)
    rect[0] = points[np.argmin(s)]
    rect[2] = points[np.argmax(s)]

    diff = np.diff(points, axis=1)
    rect[1] = points[np.argmin(diff)]
    rect[3] = points[np.argmax(diff)]

    return rect


def perspective_transform(image, points):
    """
    Convert document from tilted perspective to flat top-down view.
    """
    rect = order_points(points)
    top_left, top_right, bottom_right, bottom_left = rect

    width_a = np.linalg.norm(bottom_right - bottom_left)
    width_b = np.linalg.norm(top_right - top_left)
    max_width = int(max(width_a, width_b))

    height_a = np.linalg.norm(top_right - bottom_right)
    height_b = np.linalg.norm(top_left - bottom_left)
    max_height = int(max(height_a, height_b))

    destination = np.array(
        [
            [0, 0],
            [max_width - 1, 0],
            [max_width - 1, max_height - 1],
            [0, max_height - 1],
        ],
        dtype="float32",
    )

    matrix = cv2.getPerspectiveTransform(rect, destination)
    warped = cv2.warpPerspective(image, matrix, (max_width, max_height))

    return warped


def maybe_save_image(output_dir: Path, name: str, image, *, enabled: bool) -> Path | None:
    if not enabled:
        return None
    return save_image(output_dir, name, image)


def find_document_contour(image, output_dir: Path | None = None, *, save_debug_images: bool = False):
    """
    Find the best 4-point contour, usually the document.
    Then return its 4 points.
    """

    resized = image.copy()
    if output_dir is not None:
        maybe_save_image(output_dir, "01_resized.png", resized, enabled=save_debug_images)

    image_h, image_w = resized.shape[:2]
    image_area = image_h * image_w

    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
    if output_dir is not None:
        maybe_save_image(output_dir, "02_gray.png", gray, enabled=save_debug_images)

    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    if output_dir is not None:
        maybe_save_image(output_dir, "03_blurred.png", blurred, enabled=save_debug_images)

    edges = cv2.Canny(blurred, 75, 200)
    if output_dir is not None:
        maybe_save_image(output_dir, "04_edges.png", edges, enabled=save_debug_images)

    # Close broken document borders.
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    edges_closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel, iterations=2)
    if output_dir is not None:
        maybe_save_image(output_dir, "04_1_edges_closed.png", edges_closed, enabled=save_debug_images)

    contours, _ = cv2.findContours(
        edges_closed.copy(),
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE,
    )

    contours = sorted(contours, key=cv2.contourArea, reverse=True)

    document_contour = None

    for contour in contours:
        area = cv2.contourArea(contour)

        # Ignore small noise.
        if area < image_area * 0.05:
            continue

        # Ignore full image border if detected.
        if area > image_area * 0.98:
            continue

        perimeter = cv2.arcLength(contour, True)
        approx = cv2.approxPolyDP(contour, 0.02 * perimeter, True)

        if len(approx) == 4:
            document_contour = approx
            break

    if document_contour is None:
        return None

    outlined = resized.copy()
    cv2.drawContours(outlined, [document_contour], -1, (0, 255, 0), 3)
    if output_dir is not None:
        maybe_save_image(output_dir, "05_detected_document.png", outlined, enabled=save_debug_images)

    x, y, w, h = cv2.boundingRect(document_contour)
    cropped = resized[y:y + h, x:x + w]
    if output_dir is not None:
        maybe_save_image(output_dir, "06_cropped.png", cropped, enabled=save_debug_images)

    points = document_contour.reshape(4, 2).astype("float32")

    return points


def remove_shadows(gray_image):
    """
    Simple shadow removal using morphology.
    """
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 25))
    background = cv2.morphologyEx(gray_image, cv2.MORPH_CLOSE, kernel)
    normalized = cv2.divide(gray_image, background, scale=255)

    return normalized


def preprocess_document(
    image_path: str,
    output_dir: str | Path,
    return_step: str = "enhanced",
    *,
    save_debug_images: bool = False,
    output_name: str = "preprocessed_for_ocr.png",
) -> Path:
    """
    Preprocess image before OCR.

    Keeps preprocessing steps in memory and writes only the selected OCR working image.
    Intermediate debug images are saved only when save_debug_images=True.

    return_step options:
    - "warped": perspective-corrected color image
    - "gray": grayscale warped image
    - "shadow_removed": grayscale after shadow removal
    - "enhanced": shadow removed + contrast enhanced
    - "adaptive": adaptive threshold image
    - "otsu": otsu threshold image
    - "sharpened": sharpened enhanced image
    """

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    debug_dir = output_dir / "debug_images"

    image = cv2.imread(image_path)

    if image is None:
        raise FileNotFoundError(f"Image not found: {image_path}")

    maybe_save_image(debug_dir, "00_original.png", image, enabled=save_debug_images)

    document_points = find_document_contour(image, debug_dir, save_debug_images=save_debug_images)

    if document_points is not None:
        warped = perspective_transform(image, document_points)
    else:
        print("Document contour was not found. Using original image instead.")
        warped = image.copy()
    maybe_save_image(debug_dir, "06_warped.png", warped, enabled=save_debug_images)

    warped_gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)
    maybe_save_image(debug_dir, "07_warped_gray.png", warped_gray, enabled=save_debug_images)

    shadow_removed = remove_shadows(warped_gray)
    maybe_save_image(debug_dir, "08_shadow_removed.png", shadow_removed, enabled=save_debug_images)

    clahe = cv2.createCLAHE(
        clipLimit=2.0,
        tileGridSize=(8, 8),
    )
    enhanced = clahe.apply(shadow_removed)
    maybe_save_image(debug_dir, "09_contrast_enhanced.png", enhanced, enabled=save_debug_images)

    adaptive_threshold = cv2.adaptiveThreshold(
        enhanced,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        15,
    )
    maybe_save_image(debug_dir, "10_adaptive_threshold.png", adaptive_threshold, enabled=save_debug_images)

    _, otsu_threshold = cv2.threshold(
        enhanced,
        0,
        255,
        cv2.THRESH_BINARY + cv2.THRESH_OTSU,
    )
    maybe_save_image(debug_dir, "11_otsu_threshold.png", otsu_threshold, enabled=save_debug_images)

    sharpen_kernel = np.array(
        [
            [0, -1, 0],
            [-1, 5, -1],
            [0, -1, 0],
        ]
    )
    sharpened = cv2.filter2D(enhanced, -1, sharpen_kernel)
    maybe_save_image(debug_dir, "12_sharpened.png", sharpened, enabled=save_debug_images)

    step_images = {
        "warped": warped,
        "resized_color": image,
        "gray": warped_gray,
        "shadow_removed": shadow_removed,
        "enhanced": enhanced,
        "contrast_enhanced": enhanced,
        "adaptive": adaptive_threshold,
        "adaptive_threshold": adaptive_threshold,
        "otsu": otsu_threshold,
        "otsu_threshold": otsu_threshold,
        "sharpened": sharpened,
    }

    selected_image = step_images.get(return_step)

    if selected_image is None:
        valid_steps = ", ".join(step_images.keys())
        raise ValueError(
            f"Invalid return_step: {return_step}. "
            f"Valid options are: {valid_steps}"
        )

    selected_image = resize_to_max_side(selected_image)
    selected_path = save_image(output_dir, output_name, selected_image)
    print(f"Preprocessing finished. Selected OCR image: {selected_path}")

    return selected_path


if __name__ == "__main__":
    preprocess_document(
        image_path="renal_01.png",
        output_dir="output_steps",
        return_step="enhanced",
        save_debug_images=False,
    )
