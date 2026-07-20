import hashlib
import json
from pathlib import Path

import cv2
import pytest

import generateTests as gen


def image_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def small_config(tmp_path, **overrides):
    data = {
        "output_dir": tmp_path / "dataset",
        "seed": 2026,
        "languages": ["en"],
        "report_types": ["cbc"],
        "layouts": ["simple"],
        "variants": ["clean"],
        "reports_per_layout": 1,
        "image_width": 700,
        "image_height": 900,
        "include_pdf": False,
        "overwrite": True,
    }
    data.update(overrides)
    return gen.GenerationConfig(**data)


def load_manifest(root: Path):
    return json.loads((root / "manifest.json").read_text(encoding="utf-8"))


def load_truth(root: Path, entry):
    return json.loads((root / entry["ground_truth_path"]).read_text(encoding="utf-8"))


def test_deterministic_output_with_same_seed(tmp_path):
    first = small_config(tmp_path / "a", output_dir=tmp_path / "a" / "dataset", variants=["rotation_left_light"])
    second = small_config(tmp_path / "b", output_dir=tmp_path / "b" / "dataset", variants=["rotation_left_light"])

    gen.generate_dataset(first)
    gen.generate_dataset(second)
    first_entry = load_manifest(first.output_dir)["documents"][0]
    second_entry = load_manifest(second.output_dir)["documents"][0]

    assert first_entry["document_id"] == second_entry["document_id"]
    assert image_hash(first.output_dir / first_entry["input_path"]) == image_hash(second.output_dir / second_entry["input_path"])


def test_different_seed_changes_distortion_parameters(tmp_path):
    first = small_config(tmp_path / "a", output_dir=tmp_path / "a" / "dataset", seed=2026, variants=["rotation_left_light"])
    second = small_config(tmp_path / "b", output_dir=tmp_path / "b" / "dataset", seed=2027, variants=["rotation_left_light"])

    gen.generate_dataset(first)
    gen.generate_dataset(second)
    truth_a = load_truth(first.output_dir, load_manifest(first.output_dir)["documents"][0])
    truth_b = load_truth(second.output_dir, load_manifest(second.output_dir)["documents"][0])

    assert truth_a["distortion"]["parameters"] != truth_b["distortion"]["parameters"]


def test_cbc_rows_contain_required_tests():
    names = {row.test_name_en for row in gen.CBC_ROWS}

    assert {"Hemoglobin", "White Blood Cell Count", "Platelet Count", "Basophils"} <= names
    assert len(gen.CBC_ROWS) >= 14


def test_diabetes_rows_contain_required_tests():
    names = {row.test_name_en for row in gen.DIABETES_ROWS}

    assert {"Fasting Blood Glucose", "HbA1c", "C-Peptide"} <= names
    assert len(gen.DIABETES_ROWS) >= 7


def test_english_source_names_are_correctly_spelled():
    all_names = " ".join(row.test_name_en for rows in gen.REPORT_ROWS.values() for row in rows)

    for bad_name in gen.KNOWN_BAD_SOURCE_NAMES:
        assert bad_name not in all_names


def test_arabic_source_text_remains_logical_unicode():
    text = gen.CBC_ROWS[0].test_name_ar

    assert "الهيموغلوبين" in text
    assert "\u202e" not in text
    assert "\u202d" not in text


def test_every_required_variant_has_a_difficulty():
    assert set(gen.ALL_VARIANTS) <= set(gen.VARIANT_DIFFICULTY)


def test_light_distortion_is_weaker_than_heavy_distortion():
    image = gen.render_report_image(
        report_type="cbc",
        language="en",
        layout="simple",
        patient=gen.patient_for(1),
        width=700,
        height=900,
    )

    _, light = gen.apply_variant(image, "blur_light", gen.random.Random(1))
    _, heavy = gen.apply_variant(image, "blur_heavy", gen.random.Random(1))

    assert light["parameters"]["kernel"] < heavy["parameters"]["kernel"]


def test_clean_variant_does_not_apply_distortion():
    image = gen.render_report_image(
        report_type="diabetes",
        language="en",
        layout="simple",
        patient=gen.patient_for(1),
        width=700,
        height=900,
    )
    clean, distortion = gen.apply_variant(image, "clean", gen.random.Random(1))

    assert distortion == {"type": "clean", "parameters": {}}
    assert (clean == image).all()


def test_rotation_direction_is_correct():
    image = gen.render_report_image(
        report_type="cbc",
        language="en",
        layout="simple",
        patient=gen.patient_for(1),
        width=700,
        height=900,
    )

    _, left = gen.apply_variant(image, "rotation_left_light", gen.random.Random(1))
    _, right = gen.apply_variant(image, "rotation_right_light", gen.random.Random(1))

    assert left["parameters"]["angle_degrees"] < 0
    assert right["parameters"]["angle_degrees"] > 0


def test_perspective_output_size_is_valid():
    image = gen.render_report_image(
        report_type="cbc",
        language="en",
        layout="bordered",
        patient=gen.patient_for(1),
        width=700,
        height=900,
    )
    distorted, _ = gen.apply_variant(image, "perspective_heavy", gen.random.Random(1))

    assert distorted.shape == image.shape


def test_partial_crop_never_creates_empty_image():
    image = gen.render_report_image(
        report_type="cbc",
        language="en",
        layout="compact",
        patient=gen.patient_for(1),
        width=700,
        height=900,
    )
    distorted, params = gen.apply_variant(image, "partial_crop_light", gen.random.Random(1))

    assert distorted.shape == image.shape
    assert sum(params["parameters"].values()) >= 0


def test_jpeg_compression_returns_readable_image(tmp_path):
    image = gen.render_report_image(
        report_type="diabetes",
        language="en",
        layout="simple",
        patient=gen.patient_for(1),
        width=700,
        height=900,
    )
    compressed, _ = gen.apply_variant(image, "jpeg_compression_heavy", gen.random.Random(1))
    path = tmp_path / "compressed.jpg"
    gen.save_image(path, compressed)

    assert cv2.imread(str(path)) is not None


def test_manifest_paths_are_relative(tmp_path):
    config = small_config(tmp_path)
    gen.generate_dataset(config)
    entry = load_manifest(config.output_dir)["documents"][0]

    assert not Path(entry["input_path"]).is_absolute()
    assert ".." not in Path(entry["input_path"]).parts


def test_document_ids_are_unique(tmp_path):
    config = small_config(tmp_path, variants=["clean", "mixed_easy"], layouts=["simple", "bordered"])
    gen.generate_dataset(config)
    ids = [entry["document_id"] for entry in load_manifest(config.output_dir)["documents"]]

    assert len(ids) == len(set(ids))


def test_every_image_has_matching_ground_truth(tmp_path):
    config = small_config(tmp_path, variants=["clean", "mixed_easy"])
    gen.generate_dataset(config)

    for entry in load_manifest(config.output_dir)["documents"]:
        assert (config.output_dir / entry["input_path"]).exists()
        assert (config.output_dir / entry["ground_truth_path"]).exists()


def test_ground_truth_values_remain_unchanged_by_distortion(tmp_path):
    config = small_config(tmp_path, variants=["clean", "mixed_hard"])
    gen.generate_dataset(config)
    entries = load_manifest(config.output_dir)["documents"]
    truths = [load_truth(config.output_dir, entry) for entry in entries]

    assert truths[0]["rows"] == truths[1]["rows"]


def test_report_type_filtering_works(tmp_path):
    config = small_config(tmp_path, report_types=["diabetes"], variants=["clean"])
    gen.generate_dataset(config)

    assert {entry["report_type"] for entry in load_manifest(config.output_dir)["documents"]} == {"diabetes"}


def test_language_filtering_works(tmp_path):
    config = small_config(tmp_path, languages=["ar"], variants=["clean"])
    gen.generate_dataset(config)

    assert {entry["language"] for entry in load_manifest(config.output_dir)["documents"]} == {"ar"}


def test_layout_filtering_works(tmp_path):
    config = small_config(tmp_path, layouts=["compact"], variants=["clean"])
    gen.generate_dataset(config)

    assert {entry["layout"] for entry in load_manifest(config.output_dir)["documents"]} == {"compact"}


def test_variant_filtering_works(tmp_path):
    config = small_config(tmp_path, variants=["clean", "rotation_right_light"])
    gen.generate_dataset(config)

    assert {entry["variant"] for entry in load_manifest(config.output_dir)["documents"]} == {"clean", "rotation_right_light"}


def test_overwrite_protection_works(tmp_path):
    config = small_config(tmp_path, overwrite=True)
    gen.generate_dataset(config)

    protected = small_config(tmp_path, overwrite=False)
    with pytest.raises(FileExistsError):
        gen.generate_dataset(protected)


def test_generation_summary_counts_are_correct(tmp_path):
    config = small_config(
        tmp_path,
        languages=["en", "ar"],
        report_types=["cbc", "diabetes"],
        layouts=["simple"],
        variants=["clean", "mixed_easy"],
    )
    result = gen.generate_dataset(config)

    assert result["generation_report"]["images_generated"] == 8
    assert result["generation_report"]["counts_by_variant"] == {"clean": 4, "mixed_easy": 4}


def test_arabic_and_english_layouts_render_without_exception():
    for language in ["en", "ar"]:
        image = gen.render_report_image(
            report_type="cbc",
            language=language,
            layout="bordered",
            patient=gen.patient_for(1),
            width=700,
            height=900,
        )
        assert image.shape == (900, 700, 3)


def test_ground_truth_schema_contains_required_keys(tmp_path):
    config = small_config(tmp_path, report_types=["diabetes"], languages=["ar"], variants=["shadow_light"])
    gen.generate_dataset(config)
    truth = load_truth(config.output_dir, load_manifest(config.output_dir)["documents"][0])

    assert set(["document_id", "report_type", "language", "layout", "variant", "difficulty", "rows", "distortion"]) <= set(truth)
    assert set(["test_name", "canonical_name", "test_code", "result_value", "unit", "reference_range"]) <= set(truth["rows"][0])
