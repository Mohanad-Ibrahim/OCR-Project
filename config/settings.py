import os
from dataclasses import dataclass, field


def env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class AppSettings:
    image_path: str = r"renal_01.png"
    output_dir: str = r"./table_row_building_output1"
    device: str = "cpu"
    paddle_lang: str = "ar"
    min_match_score: float = 0.78
    y_tolerance: int = 18
    draw_column_bounds: bool = True
    draw_row_boxes: bool = True
    save_debug_images: bool = field(default_factory=lambda: env_bool("SAVE_DEBUG_IMAGES", False))

    use_preprocessing: bool = True
    preprocessing_step: str = "enhanced"
    adaptive_preprocessing_candidate_steps: tuple[str, ...] = (
        "original",
        "resized_color",
        "gray",
        "shadow_removed",
        "contrast_enhanced",
        "adaptive_threshold",
        "otsu_threshold",
        "sharpened",
    )
    adaptive_preprocessing_max_candidates: int | None = None

    pdf_max_size_bytes: int = 50 * 1024 * 1024
    pdf_max_page_count: int = 25
    pdf_render_dpi: int = 200
    pdf_max_rendered_width: int = 2200
    pdf_max_rendered_height: int = 3000
    pdf_max_rendered_pixels: int = 4_500_000
    pdf_max_total_rendered_pixels: int = 30_000_000
