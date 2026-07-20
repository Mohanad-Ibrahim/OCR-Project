# Medical Test Registry Guide

## Purpose

The medical test registry is the data-driven source for OCR medical test-name normalization.

Simple additions of tests, display names, exact aliases, or compact aliases should normally require only editing:

```text
medical_registry/tests.v1.json
```

Python normalization code should change only when new context semantics are needed.

## Schema

Top-level structure:

```json
{
  "schema_version": "1.0",
  "tests": []
}
```

Each enabled test entry supports:

- `test_code`: stable machine identifier that does not depend on display text, such as `CBC_HGB` or `RENAL_CREATININE`.
- `canonical_name`: human-readable normalized display name returned by OCR postprocessing.
- `category`: broad grouping such as `CBC`, `CBC Differential`, or `Renal`.
- `aliases`: exact aliases after safe punctuation and spacing normalization.
- `compact_aliases`: aliases where spaces or punctuation may be missing, such as `RBCCOUNT`.
- `expected_unit_families`: optional hints such as `percent`, `mass_concentration`, `cells_per_volume`, `absolute_count`, or `ratio`.
- `result_kind`: optional result shape such as `numeric`, `text`, `ratio`, `count`, or `percentage`.
- `context_rules`: optional disambiguation rules for variants such as percentage versus absolute differential counts.
- `notes`: maintainer notes.
- `enabled`: boolean switch.
- `kbs_test_id`: optional future mapping field; do not invent IDs.

## Adding A Test

1. Choose a stable `test_code` that will not change if the display name changes.
2. Add the canonical display name.
3. Add only aliases that clearly identify that one test.
4. Add compact aliases only when missing punctuation or spacing is common and unambiguous.
5. Run registry validation and unit tests.

## Adding An Alias

Add the alias to `aliases` when punctuation and spacing are expected to be readable enough.

Do not add broad ambiguous aliases. Avoid standalone aliases like:

- `HB`
- `CELL COUNT`
- `PROTEIN`

These can match multiple medical concepts.

## Adding A Compact Alias

Use `compact_aliases` for no-space/no-punctuation OCR forms:

```json
"compact_aliases": ["RBCCOUNT"]
```

The validator rejects duplicate compact aliases across enabled tests unless the entries are explicitly context-disambiguated.

## Percentage Versus Absolute Variants

Use `context_rules` when the same visible base name can mean multiple canonical tests depending on marker or unit.

Example:

```json
"context_rules": {
  "base_aliases": ["NEUTROPHILS", "NEUTROPHIL", "NEUT"],
  "required_markers": ["#"],
  "forbidden_markers": ["%"],
  "allowed_unit_families": ["absolute_count", "cells_per_volume"]
}
```

Context is used only to disambiguate plausible candidates. Numeric value alone is never used to infer test identity.

## CRP Example

```json
{
  "test_code": "INFLAMMATION_CRP",
  "canonical_name": "C-Reactive Protein",
  "category": "Inflammation",
  "aliases": [
    "CRP",
    "C REACTIVE PROTEIN",
    "C-REACTIVE PROTEIN"
  ],
  "compact_aliases": [
    "CREACTIVEPROTEIN"
  ],
  "expected_unit_families": [
    "mass_concentration"
  ],
  "result_kind": "numeric",
  "context_rules": {},
  "notes": "",
  "enabled": true
}
```

## Validation

Run:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe scripts\validate_medical_registry.py
```

Validation rejects:

- unsupported schema versions
- missing required fields
- duplicate `test_code`
- duplicate enabled canonical names
- aliases assigned to multiple enabled tests without context disambiguation
- empty aliases
- punctuation-only aliases
- aliases that normalize to an empty key
- non-boolean `enabled` values

## Testing Registry Changes

Run:

```powershell
C:\Users\Mohanad\.conda\envs\env311\python.exe -m pytest tests\unit -q
```

Unresolved names remain preserved as raw OCR values with `normalization_status: unresolved`. Registry changes must not convert unknown OCR noise into medical concepts.
