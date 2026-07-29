# Tests for powerbi-reports-data-model

This directory contains the test suite for the Power BI reports data model extraction tool.

## Running Tests

### Prerequisites

Install test dependencies:

```bash
uv pip install -e ".[dev]"
# or
pip install -e ".[dev]"
```

### Run All Tests

```bash
pytest
```

### Run Specific Test File

```bash
pytest tests/test_config.py
pytest tests/test_extract_pbix_to_sql.py
pytest tests/test_extract_pbix_layout_draft.py
```

### Run Specific Test Class or Function

```bash
pytest tests/test_config.py::TestSettings
pytest tests/test_config.py::TestSettings::test_connection_string_windows_auth
```

### Run with Coverage

```bash
pytest --cov=. --cov-report=html
```

This generates an HTML coverage report in `htmlcov/index.html`.

### Run with Verbose Output

```bash
pytest -v
```

### Run Tests by Marker

Tests are marked with markers for easy filtering:

```bash
# Run only unit tests
pytest -m unit

# Run only integration tests
pytest -m integration
```

## Test Structure

### `conftest.py`

Contains pytest fixtures and configuration:
- `temp_pbix_file` - Temporary .pbix file for testing
- `temp_dir` - Temporary directory for test files
- `mock_settings` - Mock Settings object
- `mock_cursor` - Mock database cursor
- `env_clean` - Fixture to clean environment variables for isolated tests

### `test_config.py`

Tests for configuration module (`config.py`):
- `TestGetBool` - Tests for the `_get_bool()` helper function
- `TestSettings` - Tests for the `Settings` dataclass
  - Connection string generation for Windows and SQL auth
  - Immutability (frozen dataclass)
  - Encryption options
- `TestLoadSettings` - Tests for the `load_settings()` function
  - Environment variable parsing
  - Default values
  - Validation

### `test_extract_pbix_to_sql.py`

Tests for the main extraction module (`extract_pbix_to_sql.py`):
- `TestSha256OfFile` - Tests for file hash calculation
- `TestDfCol` - Tests for DataFrame column name matching
- `TestDfToJson` - Tests for DataFrame to JSON conversion
- `TestSafeExecutemany` - Tests for safe batch database inserts
- `TestColoredFormatter` - Tests for logging formatting

### `test_extract_pbix_layout_draft.py`

Tests for the layout extraction module (`extract_pbix_layout_draft.py`):
- `TestPbixLayoutExtractorInit` - Tests for extractor initialization
- `TestPbixLayoutExtractorJsonExtraction` - Tests for JSON extraction from zip files
- `TestPbixLayoutExtractorRawExtraction` - Tests for raw file extraction
- `TestPbixLayoutExtractorLayoutParsing` - Tests for layout data parsing
- `TestPbixLayoutExtractorIntegration` - Integration tests

## Test Coverage

The test suite aims for high coverage of:
- Configuration loading and validation
- Helper functions (file hashing, JSON conversion, etc.)
- Data parsing and transformation
- Error handling and edge cases
- Logging and formatting

Note: Database-related functions (insert_*, process_file) are primarily tested through mocking since they require a live SQL Server connection.

## Writing New Tests

When adding new tests:

1. Create or modify the appropriate test file
2. Follow the naming convention: `test_<module>.py` and `Test<Feature>`
3. Use descriptive test function names: `test_<specific_behavior>`
4. Add docstrings to test classes and complex tests
5. Use appropriate fixtures from `conftest.py`
6. Mark integration tests with `@pytest.mark.integration`
7. Mark slow tests with `@pytest.mark.slow`

Example:

```python
def test_my_feature(mock_settings):
    """Test that my feature works correctly."""
    result = some_function(mock_settings)
    assert result == expected_value
```

## Continuous Integration

These tests are designed to run in CI/CD pipelines. Ensure:
- No tests require external resources (database, network, etc.)
- All file I/O uses temporary directories
- Tests are deterministic and don't depend on execution order
- Tests clean up after themselves

## Troubleshooting

### "ModuleNotFoundError: No module named 'config'"

Make sure you're running tests from the project root:
```bash
cd /path/to/powerbi-reports-data-model
pytest
```

### Tests fail with database errors

This is expected if you run DB-related tests without a SQL Server connection. Most tests use mocking to avoid this, but if you see real connection errors, make sure your mock cursor is properly configured.

### Import errors for pbixray

Some tests mock the pbixray library. If you see import errors:
```bash
pip install pbixray>=0.15.0
```

## Performance

Tests should run in under a few seconds total. If a test is slow:
- Use `@pytest.mark.slow` decorator
- Consider using mocks instead of real file I/O
- Check for unnecessary sleeps or network calls
