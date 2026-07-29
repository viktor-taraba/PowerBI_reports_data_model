import json
import pytest
import zipfile
from pathlib import Path
from unittest.mock import patch, MagicMock
from extract_pbix_layout_draft import PbixLayoutExtractor


class TestPbixLayoutExtractorInit:
    """Tests for PbixLayoutExtractor initialization."""

    def test_init_with_valid_pbix(self, temp_pbix_file):
        """Test initialization with a valid .pbix file."""
        extractor = PbixLayoutExtractor(temp_pbix_file)
        assert extractor.pbix_path == temp_pbix_file

    def test_init_with_string_path(self, temp_pbix_file):
        """Test initialization with string path."""
        extractor = PbixLayoutExtractor(str(temp_pbix_file))
        assert extractor.pbix_path == temp_pbix_file

    def test_init_with_missing_file(self, temp_dir):
        """Test initialization fails with non-existent file."""
        missing_file = temp_dir / "missing.pbix"
        with pytest.raises(FileNotFoundError):
            PbixLayoutExtractor(missing_file)

    def test_init_with_wrong_extension(self, temp_dir):
        """Test initialization fails with wrong file extension."""
        wrong_file = temp_dir / "file.txt"
        wrong_file.touch()
        with pytest.raises(ValueError, match="File must be .pbix"):
            PbixLayoutExtractor(wrong_file)

    def test_init_with_uppercase_extension(self, temp_dir):
        """Test initialization works with uppercase .PBIX extension."""
        pbix_file = temp_dir / "file.PBIX"
        pbix_file.write_bytes(b"test")
        extractor = PbixLayoutExtractor(pbix_file)
        assert extractor.pbix_path == pbix_file


class TestPbixLayoutExtractorJsonExtraction:
    """Tests for JSON extraction from zip files."""

    def test_extract_json_from_zip_valid(self, temp_dir):
        """Test extracting a valid JSON file from zip."""
        # Create a test pbix (zip) file with JSON content
        pbix_file = temp_dir / "test.pbix"
        test_data = {"key": "value", "nested": {"inner": 123}}

        with zipfile.ZipFile(pbix_file, "w") as zf:
            # UTF-16-LE encoded JSON (typical for Power BI)
            json_content = json.dumps(test_data).encode("utf-16-le")
            zf.writestr("Report/Layout", json_content)

        extractor = PbixLayoutExtractor(pbix_file)
        result = extractor._extract_json_from_zip("Report/Layout")

        assert result is not None
        assert result["key"] == "value"
        assert result["nested"]["inner"] == 123

    def test_extract_json_from_zip_missing_file(self, temp_pbix_file):
        """Test extracting non-existent file from zip returns None."""
        extractor = PbixLayoutExtractor(temp_pbix_file)
        result = extractor._extract_json_from_zip("NonExistent/File")
        assert result is None

    def test_extract_json_from_zip_utf8_fallback(self, temp_dir):
        """Test fallback to UTF-8 if UTF-16-LE fails."""
        pbix_file = temp_dir / "test.pbix"
        test_data = {"test": "value"}

        with zipfile.ZipFile(pbix_file, "w") as zf:
            # Write as UTF-8 instead of UTF-16-LE
            json_content = json.dumps(test_data).encode("utf-8")
            zf.writestr("Report/Layout", json_content)

        extractor = PbixLayoutExtractor(pbix_file)
        result = extractor._extract_json_from_zip("Report/Layout")

        assert result is not None
        assert result["test"] == "value"

    def test_extract_json_from_corrupted_zip(self, temp_dir):
        """Test extracting from corrupted zip returns None."""
        pbix_file = temp_dir / "corrupted.pbix"
        pbix_file.write_bytes(b"not a valid zip")

        extractor = PbixLayoutExtractor(pbix_file)
        result = extractor._extract_json_from_zip("Report/Layout")
        assert result is None

    def test_extract_json_from_invalid_json(self, temp_dir):
        """Test extracting invalid JSON returns None."""
        pbix_file = temp_dir / "test.pbix"

        with zipfile.ZipFile(pbix_file, "w") as zf:
            zf.writestr("Report/Layout", b"{invalid json")

        extractor = PbixLayoutExtractor(pbix_file)
        result = extractor._extract_json_from_zip("Report/Layout")
        assert result is None


class TestPbixLayoutExtractorRawExtraction:
    """Tests for raw file extraction from zip."""

    def test_extract_raw_file_valid(self, temp_dir):
        """Test extracting raw text file from zip."""
        pbix_file = temp_dir / "test.pbix"
        test_content = "Raw text content\nLine 2"

        with zipfile.ZipFile(pbix_file, "w") as zf:
            zf.writestr("Report/Metadata", test_content.encode("utf-16-le"))

        extractor = PbixLayoutExtractor(pbix_file)
        result = extractor._extract_raw_file("Report/Metadata")

        assert result is not None
        assert "Raw text content" in result

    def test_extract_raw_file_missing(self, temp_pbix_file):
        """Test extracting non-existent raw file returns None."""
        extractor = PbixLayoutExtractor(temp_pbix_file)
        result = extractor._extract_raw_file("NonExistent/File")
        assert result is None

    def test_extract_raw_file_utf8_fallback(self, temp_dir):
        """Test fallback to UTF-8 for raw file extraction."""
        pbix_file = temp_dir / "test.pbix"
        test_content = "UTF-8 content"

        with zipfile.ZipFile(pbix_file, "w") as zf:
            zf.writestr("Report/Metadata", test_content.encode("utf-8"))

        extractor = PbixLayoutExtractor(pbix_file)
        result = extractor._extract_raw_file("Report/Metadata")

        assert result is not None
        assert test_content in result


class TestPbixLayoutExtractorLayoutParsing:
    """Tests for layout data parsing."""

    def test_parse_layout_basic(self, temp_dir):
        """Test basic layout parsing."""
        pbix_file = temp_dir / "test.pbix"
        pbix_file.touch()  # Create the file
        extractor = PbixLayoutExtractor(pbix_file)

        layout_data = {
            "sections": [
                {
                    "id": "section1",
                    "name": "Page1",
                    "displayName": "Page 1",
                    "filters": [],
                    "ordinal": 0,
                    "visualContainers": [],
                }
            ]
        }

        result = extractor._parse_layout(layout_data)
        assert "sections" in result or isinstance(result, dict)

    def test_parse_layout_with_visuals(self, temp_dir):
        """Test parsing layout with visual elements."""
        pbix_file = temp_dir / "test.pbix"
        pbix_file.touch()  # Create the file
        extractor = PbixLayoutExtractor(pbix_file)

        layout_data = {
            "sections": [
                {
                    "id": "section1",
                    "name": "Page1",
                    "displayName": "Page 1",
                    "filters": [],
                    "ordinal": 0,
                    "visualContainers": [
                        {
                            "name": "visual1",
                            "x": 0,
                            "y": 0,
                            "z": 0,
                            "width": 100,
                            "height": 100,
                        }
                    ],
                }
            ]
        }

        result = extractor._parse_layout(layout_data)
        assert result is not None

    def test_parse_layout_empty_sections(self, temp_dir):
        """Test parsing layout with empty sections."""
        pbix_file = temp_dir / "test.pbix"
        pbix_file.touch()  # Create the file
        extractor = PbixLayoutExtractor(pbix_file)

        layout_data = {"sections": []}
        result = extractor._parse_layout(layout_data)
        assert result is not None

    def test_parse_layout_missing_sections(self, temp_dir):
        """Test parsing layout without sections key."""
        pbix_file = temp_dir / "test.pbix"
        pbix_file.touch()  # Create the file
        extractor = PbixLayoutExtractor(pbix_file)

        layout_data = {}
        result = extractor._parse_layout(layout_data)
        assert result is not None

    def test_parse_layout_with_visual_config(self, temp_dir):
        """Test parsing layout with complex visual configuration."""
        pbix_file = temp_dir / "test.pbix"
        pbix_file.touch()  # Create the file
        extractor = PbixLayoutExtractor(pbix_file)

        config_dict = {
            "name": "Table Visual",
            "singleVisual": {
                "visualType": "table",
                "projections": {
                    "Values": [{"displayName": "Column1"}]
                },
            },
        }

        layout_data = {
            "sections": [
                {
                    "id": "section1",
                    "name": "Page1",
                    "displayName": "Page 1",
                    "filters": [],
                    "ordinal": 0,
                    "visualContainers": [
                        {
                            "name": "visual1",
                            "x": 0,
                            "y": 0,
                            "z": 0,
                            "width": 100,
                            "height": 100,
                            "config": json.dumps(config_dict),
                        }
                    ],
                }
            ]
        }

        result = extractor._parse_layout(layout_data)
        assert result is not None


class TestPbixLayoutExtractorIntegration:
    """Integration tests for PbixLayoutExtractor."""

    def test_extractor_with_minimal_pbix(self, temp_dir):
        """Test extractor with a minimal but valid pbix structure."""
        pbix_file = temp_dir / "test.pbix"

        with zipfile.ZipFile(pbix_file, "w") as zf:
            # Add Report/Layout
            layout = {"sections": []}
            zf.writestr("Report/Layout", json.dumps(layout).encode("utf-16-le"))

            # Add Report/Metadata
            metadata = {"name": "TestReport"}
            zf.writestr(
                "Report/Metadata",
                json.dumps(metadata).encode("utf-16-le"),
            )

        extractor = PbixLayoutExtractor(pbix_file)
        assert extractor.pbix_path == pbix_file

        # Test extraction methods work
        layout_result = extractor._extract_json_from_zip("Report/Layout")
        assert layout_result is not None

    def test_extractor_handles_missing_metadata_gracefully(self, temp_pbix_file):
        """Test that extractor handles missing metadata gracefully."""
        extractor = PbixLayoutExtractor(temp_pbix_file)

        # Should not raise exception
        result = extractor._extract_json_from_zip("Report/Layout")
        assert result is None  # File doesn't exist in our minimal test pbix
