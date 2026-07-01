import argparse

from config.settings import AppSettings
from pipeline import run_pipeline
from ocr.paddle_engine import create_paddle_engine


PREPROCESSING_STEPS = {
    "1": "warped",
    "2": "gray",
    "3": "shadow_removed",
    "4": "enhanced",
    "5": "adaptive",
    "6": "otsu",
    "7": "sharpened",
    "0": "none",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Detect lab table columns and build rows from OCR output."
    )

    parser.add_argument("--output", default="./table_row_building_output1", help="Output directory")
    parser.add_argument("--device", default="cpu", help="PaddleOCR device: cpu or gpu")
    parser.add_argument("--lang", default="ar", help="PaddleOCR language, for example: ar or en")
    parser.add_argument("--min-match-score", type=float, default=0.78, help="Minimum alias match score")
    parser.add_argument("--y-tolerance", type=int, default=18, help="Y-axis tolerance for line grouping")
    parser.add_argument("--no-column-bounds", action="store_true", help="Do not draw estimated column bounds")
    parser.add_argument("--no-row-boxes", action="store_true", help="Do not draw row boxes on combined output")

    return parser.parse_args()


def ask_image_path() -> str:
    while True:
        image_path = input("\nPlease enter the path of the image/PDF file or 0 to exit: ").strip()

        if image_path:
            return image_path

        print("Path cannot be empty.")


def ask_preprocessing_step() -> tuple[bool, str]:
    print("\nChoose preprocessing method:")
    print("0 - No preprocessing")
    print("1 - warped          | crop + perspective correction")
    print("2 - gray            | grayscale")
    print("3 - shadow_removed  | remove shadows")
    print("4 - enhanced        | contrast enhanced / recommended")
    print("5 - adaptive        | adaptive threshold")
    print("6 - otsu            | otsu threshold")
    print("7 - sharpened       | sharpened image")

    while True:
        choice = input("Enter choice number: ").strip()

        step = PREPROCESSING_STEPS.get(choice)

        if step is None:
            print("Invalid choice. Please choose a number from 0 to 7.")
            continue

        if step == "none":
            return False, "enhanced"

        return True, step


def main():
    args = parse_args()

    settings = AppSettings(
        image_path="",
        output_dir=args.output,
        device=args.device,
        paddle_lang=args.lang,
        min_match_score=args.min_match_score,
        y_tolerance=args.y_tolerance,
        draw_column_bounds=not args.no_column_bounds,
        draw_row_boxes=not args.no_row_boxes,
        use_preprocessing=True,
        preprocessing_step="enhanced",
    )

    print("Creating PaddleOCR engine...")
    ocr = create_paddle_engine(settings)

    while True:
        image_path = ask_image_path()

        if image_path == "0":
            print("Exit.")
            break

        use_preprocessing, preprocessing_step = ask_preprocessing_step()

        settings.image_path = image_path
        settings.use_preprocessing = use_preprocessing
        settings.preprocessing_step = preprocessing_step

        print("\nStarting pipeline...")
        print(f"Input file: {settings.image_path}")

        if settings.use_preprocessing:
            print(f"Preprocessing step: {settings.preprocessing_step}")
        else:
            print("Preprocessing: disabled")

        full_result = run_pipeline(settings, ocr=ocr)

        print("\nDone processing:", image_path)


if __name__ == "__main__":
    main()