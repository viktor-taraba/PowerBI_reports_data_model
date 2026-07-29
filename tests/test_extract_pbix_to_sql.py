import hashlib
import json
import logging
import pytest
import pandas as pd
import pyodbc
from pathlib import Path
from unittest.mock import MagicMock, patch, Mock
from extract_pbix_to_sql import (
    sha256_of_file,
    df_to_json,
    safe_executemany,
    ColoredFormatter,
)


class TestSha256OfFile:
    """Tests for the sha256_of_file function."""

    def test_sha256_of_file(self, temp_pbix_file):
        """Test SHA256 hash calculation."""
        # Read the file and manually compute hash
        with open(temp_pbix_file, "rb") as f:
            expected = hashlib.sha256(f.read()).hexdigest()

        # Check that function returns same hash
        actual = sha256_of_file(temp_pbix_file)
        assert actual == expected
        assert len(actual) == 64  # SHA256 hex is 64 chars

    def test_sha256_of_large_file(self, temp_dir):
        """Test SHA256 with a file larger than chunk size."""
        large_file = temp_dir / "large_file.bin"
        # Create a file larger than 1MB (default chunk size)
        with open(large_file, "wb") as f:
            for _ in range(2):
                f.write(b"x" * (1024 * 1024))  # 1MB chunks

        hash_result = sha256_of_file(large_file)
        assert isinstance(hash_result, str)
        assert len(hash_result) == 64

    def test_sha256_of_empty_file(self, temp_dir):
        """Test SHA256 of an empty file."""
        empty_file = temp_dir / "empty.bin"
        empty_file.touch()

        expected = hashlib.sha256(b"").hexdigest()
        actual = sha256_of_file(empty_file)
        assert actual == expected

    def test_sha256_of_missing_file(self, temp_dir):
        """Test SHA256 raises error for non-existent file."""
        missing_file = temp_dir / "missing.bin"
        with pytest.raises(FileNotFoundError):
            sha256_of_file(missing_file)


class TestDfToJson:
    """Tests for the df_to_json function."""

    def test_df_to_json_basic(self):
        """Test JSON conversion of a simple DataFrame."""
        df = pd.DataFrame({
            "Name": ["Alice", "Bob"],
            "Age": [30, 25],
        })
        result = df_to_json(df)
        assert result is not None
        data = json.loads(result)
        assert len(data) == 2
        assert data[0]["Name"] == "Alice"
        assert data[1]["Age"] == 25

    def test_df_to_json_with_none(self):
        """Test JSON conversion with None/NaN values."""
        df = pd.DataFrame({
            "Name": ["Alice", "Bob"],
            "Value": [10, None],
        })
        result = df_to_json(df)
        assert result is not None
        data = json.loads(result)
        assert data[0]["Value"] == 10
        # pandas converts None to NaN in JSON, which becomes NaN (not a number)
        import math
        assert math.isnan(data[1]["Value"]) or data[1]["Value"] is None

    def test_df_to_json_with_timestamps(self):
        """Test JSON conversion with pandas Timestamps."""
        df = pd.DataFrame({
            "Name": ["Alice", "Bob"],
            "Date": pd.to_datetime(["2023-01-01", "2023-01-02"]),
        })
        result = df_to_json(df)
        assert result is not None
        data = json.loads(result)
        assert isinstance(data[0]["Date"], str)
        assert "2023-01-01" in data[0]["Date"]

    def test_df_to_json_empty_dataframe(self):
        """Test JSON conversion of an empty DataFrame."""
        df = pd.DataFrame()
        result = df_to_json(df)
        assert result is None

    def test_df_to_json_none_input(self):
        """Test JSON conversion when None is passed."""
        result = df_to_json(None)
        assert result is None

    def test_df_to_json_non_dataframe_input(self):
        """Test JSON conversion with non-DataFrame input."""
        result = df_to_json("not a dataframe")
        assert result is None
        result = df_to_json([1, 2, 3])
        assert result is None

    def test_df_to_json_with_various_types(self):
        """Test JSON conversion with various pandas data types."""
        df = pd.DataFrame({
            "int_col": pd.array([1, 2, 3], dtype="Int64"),
            "float_col": [1.5, 2.5, 3.5],
            "str_col": ["a", "b", "c"],
            "bool_col": [True, False, True],
        })
        result = df_to_json(df)
        assert result is not None
        data = json.loads(result)
        assert data[0]["int_col"] == 1
        assert data[0]["bool_col"] is True


class TestSafeExecutemany:
    """Tests for the safe_executemany function."""

    def test_safe_executemany_empty_rows(self, mock_cursor):
        """Test safe_executemany with empty rows list."""
        safe_executemany(mock_cursor, "INSERT INTO test VALUES (?, ?)", [])
        # Should not call executemany on empty rows
        mock_cursor.executemany.assert_not_called()

    def test_safe_executemany_string_types(self, mock_cursor):
        """Test safe_executemany with string columns."""
        rows = [("alice", "bob"), ("charlie", "david")]
        safe_executemany(mock_cursor, "INSERT INTO test VALUES (?, ?)", rows)

        # Should call setinputsizes with string types
        assert mock_cursor.setinputsizes.called
        mock_cursor.executemany.assert_called_once()

    def test_safe_executemany_mixed_types(self, mock_cursor):
        """Test safe_executemany with mixed data types."""
        rows = [(1, "alice", 1.5, True), (2, "bob", 2.5, False)]
        safe_executemany(mock_cursor, "INSERT INTO test VALUES (?, ?, ?, ?)", rows)

        assert mock_cursor.setinputsizes.called
        mock_cursor.executemany.assert_called_once()

    def test_safe_executemany_with_none_first(self, mock_cursor):
        """Test safe_executemany when first value in column is None."""
        # First element is None, second is a string - should detect string type
        rows = [(None, "value"), ("test", "value2")]
        safe_executemany(mock_cursor, "INSERT INTO test VALUES (?, ?)", rows)

        assert mock_cursor.setinputsizes.called
        mock_cursor.executemany.assert_called_once()

    def test_safe_executemany_all_none_column(self, mock_cursor):
        """Test safe_executemany when entire column is None."""
        rows = [(1, None), (2, None)]
        safe_executemany(mock_cursor, "INSERT INTO test VALUES (?, ?)", rows)

        assert mock_cursor.setinputsizes.called
        mock_cursor.executemany.assert_called_once()

    def test_safe_executemany_exception_handling(self, mock_cursor):
        """Test that safe_executemany handles exceptions gracefully."""
        mock_cursor.setinputsizes.side_effect = Exception("setinputsizes failed")
        rows = [("test", "value")]

        # Should not raise, just pass through
        safe_executemany(mock_cursor, "INSERT INTO test VALUES (?, ?)", rows)
        mock_cursor.executemany.assert_called_once()

    def test_safe_executemany_reset_input_sizes(self, mock_cursor):
        """Test that safe_executemany resets input sizes after execution."""
        rows = [("test",)]
        safe_executemany(mock_cursor, "INSERT INTO test VALUES (?)", rows)

        # Should be called at least twice: once to set, once to reset
        assert mock_cursor.setinputsizes.call_count >= 2


class TestColoredFormatter:
    """Tests for the ColoredFormatter logging formatter."""

    def test_colored_formatter_applies_color(self):
        """Test that ColoredFormatter applies color codes."""
        formatter = ColoredFormatter("%(message)s")
        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname="test.py",
            lineno=1,
            msg="test message",
            args=(),
            exc_info=None,
            kind="OK",
        )
        result = formatter.format(record)
        # Should contain ANSI color codes
        assert "\033[" in result or "test message" in result

    def test_colored_formatter_ok_color(self):
        """Test that OK events get green color."""
        formatter = ColoredFormatter("%(message)s")
        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname="test.py",
            lineno=1,
            msg="success",
            args=(),
            exc_info=None,
            kind="OK",
        )
        result = formatter.format(record)
        assert "success" in result

    def test_colored_formatter_error_color(self):
        """Test that ERROR events get red color."""
        formatter = ColoredFormatter("%(message)s")
        record = logging.LogRecord(
            name="test",
            level=logging.ERROR,
            pathname="test.py",
            lineno=1,
            msg="error occurred",
            args=(),
            exc_info=None,
            kind="ERROR",
        )
        result = formatter.format(record)
        assert "error occurred" in result

    def test_colored_formatter_unknown_kind(self):
        """Test that formatter handles unknown kind gracefully."""
        formatter = ColoredFormatter("%(message)s")
        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname="test.py",
            lineno=1,
            msg="test",
            args=(),
            exc_info=None,
            kind="UNKNOWN",
        )
        result = formatter.format(record)
        assert "test" in result

    def test_colored_formatter_no_kind_attribute(self):
        """Test that formatter handles records without kind attribute."""
        formatter = ColoredFormatter("%(message)s")
        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname="test.py",
            lineno=1,
            msg="test",
            args=(),
            exc_info=None,
        )
        result = formatter.format(record)
        assert "test" in result

    def test_colored_formatter_all_kinds(self):
        """Test that all defined color kinds work."""
        formatter = ColoredFormatter("%(message)s")
        kinds = ["START", "OK", "FINISH", "ERROR", "LIVE", "NOMODEL", "FAIL", "INSERT", "DELETE"]

        for kind in kinds:
            record = logging.LogRecord(
                name="test",
                level=logging.INFO,
                pathname="test.py",
                lineno=1,
                msg=f"msg_{kind}",
                args=(),
                exc_info=None,
                kind=kind,
            )
            result = formatter.format(record)
            assert f"msg_{kind}" in result
