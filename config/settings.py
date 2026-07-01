from dataclasses import dataclass


@dataclass
class AppSettings:
    image_path: str = r"1.png"
    output_dir: str = r"./table_row_building_output1"
    device: str = "cpu"
    paddle_lang: str = "ar"
    min_match_score: float = 0.78
    y_tolerance: int = 18
    draw_column_bounds: bool = True
    draw_row_boxes: bool = True

    use_preprocessing: bool = True
    preprocessing_step: str = "enhanced"