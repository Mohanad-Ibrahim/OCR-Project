from pathlib import Path

import cv2
import numpy as np


def save_image(output_dir: Path, name: str, image):
    """
    Save image inside selected preprocessing output folder.
    """
    output_dir.mkdir(parents=True, exist_ok=True)

    output_path = output_dir / name
    cv2.imwrite(str(output_path), image)

    return output_path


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


def find_document_contour(image, output_dir: Path):
    """
    Find the best 4-point contour, usually the document.
    Then return its 4 points.
    """

    resized = image.copy()
    save_image(output_dir, "01_resized.png", resized)

    image_h, image_w = resized.shape[:2]
    image_area = image_h * image_w

    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
    save_image(output_dir, "02_gray.png", gray)

    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    save_image(output_dir, "03_blurred.png", blurred)

    edges = cv2.Canny(blurred, 75, 200)
    save_image(output_dir, "04_edges.png", edges)

    # Close broken document borders.
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    edges_closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel, iterations=2)
    save_image(output_dir, "04_1_edges_closed.png", edges_closed)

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
    save_image(output_dir, "05_detected_document.png", outlined)

    x, y, w, h = cv2.boundingRect(document_contour)
    cropped = resized[y:y + h, x:x + w]
    save_image(output_dir, "06_cropped.png", cropped)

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
) -> Path:
    """
    Preprocess image before OCR.

    Saves all preprocessing steps and returns the selected image path for OCR.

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

    image = cv2.imread(image_path)

    if image is None:
        raise FileNotFoundError(f"Image not found: {image_path}")

    save_image(output_dir, "00_original.png", image)

    document_points = find_document_contour(image, output_dir)

    if document_points is not None:
        warped = perspective_transform(image, document_points)
        warped_path = save_image(output_dir, "06_warped.png", warped)
    else:
        print("Document contour was not found. Using original image instead.")
        warped = image.copy()
        warped_path = save_image(output_dir, "06_warped_fallback_original.png", warped)

    warped_gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY)
    warped_gray_path = save_image(output_dir, "07_warped_gray.png", warped_gray)

    shadow_removed = remove_shadows(warped_gray)
    shadow_removed_path = save_image(output_dir, "08_shadow_removed.png", shadow_removed)

    clahe = cv2.createCLAHE(
        clipLimit=2.0,
        tileGridSize=(8, 8),
    )
    enhanced = clahe.apply(shadow_removed)
    enhanced_path = save_image(output_dir, "09_contrast_enhanced.png", enhanced)

    adaptive_threshold = cv2.adaptiveThreshold(
        enhanced,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        15,
    )
    adaptive_path = save_image(output_dir, "10_adaptive_threshold.png", adaptive_threshold)

    _, otsu_threshold = cv2.threshold(
        enhanced,
        0,
        255,
        cv2.THRESH_BINARY + cv2.THRESH_OTSU,
    )
    otsu_path = save_image(output_dir, "11_otsu_threshold.png", otsu_threshold)

    sharpen_kernel = np.array(
        [
            [0, -1, 0],
            [-1, 5, -1],
            [0, -1, 0],
        ]
    )
    sharpened = cv2.filter2D(enhanced, -1, sharpen_kernel)
    sharpened_path = save_image(output_dir, "12_sharpened.png", sharpened)

    step_paths = {
        "warped": warped_path,
        "gray": warped_gray_path,
        "shadow_removed": shadow_removed_path,
        "enhanced": enhanced_path,
        "adaptive": adaptive_path,
        "otsu": otsu_path,
        "sharpened": sharpened_path,
    }

    selected_path = step_paths.get(return_step)

    if selected_path is None:
        valid_steps = ", ".join(step_paths.keys())
        raise ValueError(
            f"Invalid return_step: {return_step}. "
            f"Valid options are: {valid_steps}"
        )

    print(f"Preprocessing finished. Selected OCR image: {selected_path}")

    return selected_path


if __name__ == "__main__":
    preprocess_document(
        image_path="1.png",
        output_dir="output_steps",
        return_step="enhanced",
    )