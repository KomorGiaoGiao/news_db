from pathlib import Path

from tools.common.schema import validate_jsonl_file


ROOT = Path(__file__).resolve().parents[1]


def test_valid_search_result_fixture_passes_schema():
    result = validate_jsonl_file(
        ROOT / "schemas/search_result.schema.json",
        ROOT / "tests/fixtures/search_results.sample.jsonl",
    )

    assert result.valid_count == 1
    assert result.errors == []


def test_invalid_search_result_reports_schema_error():
    result = validate_jsonl_file(
        ROOT / "schemas/search_result.schema.json",
        ROOT / "tests/fixtures/search_results.invalid.jsonl",
    )

    assert result.valid_count == 0
    assert result.errors
    assert "url" in result.errors[0]

