#!/usr/bin/env python3
"""Validate standalone integration examples against DCAT-US root schemas.

This script complements test_json_schema.py by validating real-world examples
in examples/standalone/*.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing.exceptions import NoSuchResource

from test_json_schema import format_validation_errors, load_schema_registry


ROOT_SCHEMA_ALIASES = {
    "catalog": "https://resources.data.gov/dcat-us/3.0.0/definitions/catalog",
    "dataset": "https://resources.data.gov/dcat-us/3.0.0/definitions/dataset",
    "dataservice": "https://resources.data.gov/dcat-us/3.0.0/definitions/dataservice",
    "distribution": "https://resources.data.gov/dcat-us/3.0.0/definitions/distribution",
    "catalogrecord": "https://resources.data.gov/dcat-us/3.0.0/definitions/catalogrecord",
}


def normalize_root_type(value: str) -> str:
    """Normalize root type text for alias matching."""
    text = value.strip()

    # Accept compact IRIs (for example dcat:Catalog) by using the local name.
    if ":" in text and not text.startswith("http"):
        text = text.rsplit(":", 1)[-1]

    # Accept full IRIs by using the final path/hash segment.
    if "/" in text or "#" in text:
        text = text.rsplit("#", 1)[-1].rsplit("/", 1)[-1]

    return "".join(ch for ch in text.lower() if ch.isalnum())


def resolve_schema_id_from_root_type(root_type: str) -> str:
    """Resolve a root type alias to a canonical schema id."""
    alias_key = normalize_root_type(root_type)
    resolved = ROOT_SCHEMA_ALIASES.get(alias_key)
    if not resolved:
        supported = ", ".join(sorted(ROOT_SCHEMA_ALIASES))
        raise ValueError(
            f"unsupported root_type '{root_type}'. Supported aliases: {supported}"
        )
    return resolved


def infer_root_type(example: object) -> str | None:
    """Infer root type from a JSON example object using @type."""
    if isinstance(example, dict):
        value = example.get("@type")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def standalone_example_files(standalone_dir: Path) -> list[Path]:
    """Return standalone JSON examples under examples/standalone/."""
    return sorted(standalone_dir.glob("*.json"))


def run_validation(
    script_dir: Path,
    root_type_filter: str | None,
    file_filter: str | None,
    schema_id_override: str | None,
) -> int:
    registry = load_schema_registry(script_dir)
    standalone_dir = script_dir / "examples" / "standalone"
    files = standalone_example_files(standalone_dir)

    normalized_filter = normalize_root_type(root_type_filter) if root_type_filter else None

    failures: list[str] = []
    selected = 0

    for example_path in files:
        entry_file = example_path.name
        relative_file = example_path.relative_to(script_dir / "examples").as_posix()

        if file_filter and file_filter not in (entry_file, relative_file):
            continue

        label = relative_file

        with example_path.open("r", encoding="utf-8") as f:
            example = json.load(f)

        inferred_root_type = infer_root_type(example)

        if normalized_filter:
            if not inferred_root_type:
                continue
            if normalize_root_type(inferred_root_type) != normalized_filter:
                continue

        selected += 1

        if schema_id_override:
            schema_id = schema_id_override
        else:
            root_type = root_type_filter or inferred_root_type
            if not root_type:
                print(
                    f"FAIL: {label} (cannot infer root type from '@type'; use --root-type or --schema-id)"
                )
                failures.append(label)
                continue
            try:
                schema_id = resolve_schema_id_from_root_type(root_type)
            except ValueError as e:
                print(f"FAIL: {label} ({e})")
                failures.append(label)
                continue

        try:
            _ = registry[schema_id]
        except NoSuchResource:
            print(f"FAIL: {label} (schema not found: {schema_id})")
            failures.append(label)
            continue

        validator = Draft202012Validator(
            {"$ref": schema_id},
            registry=registry,
            format_checker=Draft202012Validator.FORMAT_CHECKER,
        )

        print(f"\nValidating {entry_file} against {schema_id}...")
        errors = list(validator.iter_errors(example))
        validation_passed = len(errors) == 0

        if validation_passed:
            print(f"PASS: {label}")
            continue

        print(f"FAIL: {label} (validation failed)")
        failures.append(label)

        print(f"\n  Validation errors for {label}:")
        print(format_validation_errors(errors, indent=2))

    if selected == 0:
        print("No standalone example files matched the provided filters.")
        return 1

    if failures:
        print(f"\n{len(failures)} test(s) failed")
        return 1

    print("\nAll tests passed")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate standalone integration examples in examples/standalone/*.json"
    )
    parser.add_argument(
        "--root-type",
        help="Optional root type filter or override (Catalog, Dataset, DataService, Distribution, CatalogRecord)",
    )
    parser.add_argument(
        "--file",
        dest="file_filter",
        help="Optional file filter matching basename or examples-relative path (for example onemap.json or standalone/onemap.json)",
    )
    parser.add_argument(
        "--schema-id",
        help="Optional schema id override for all selected files",
    )
    args = parser.parse_args()

    script_dir = Path(__file__).parent
    return run_validation(
        script_dir,
        args.root_type,
        args.file_filter,
        args.schema_id,
    )


if __name__ == "__main__":
    sys.exit(main())