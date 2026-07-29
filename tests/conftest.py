import os
import pytest
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch


@pytest.fixture
def temp_pbix_file():
    """Create a temporary .pbix file for testing."""
    with tempfile.NamedTemporaryFile(suffix=".pbix", delete=False) as f:
        f.write(b"test pbix content")
        temp_path = Path(f.name)
    yield temp_path
    if temp_path.exists():
        temp_path.unlink()


@pytest.fixture
def temp_dir():
    """Create a temporary directory for testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)


@pytest.fixture
def mock_settings():
    """Create a mock Settings object for testing."""
    from config import Settings
    return Settings(
        db_driver="ODBC Driver 18 for SQL Server",
        db_server="localhost",
        db_database="PbixMetadata",
        db_auth_mode="windows",
        db_uid=None,
        db_pwd=None,
        db_encrypt=True,
        db_trust_server_certificate=False,
        db_connection_timeout=30,
        pbix_folder=None,
        pbix_on_disk=False,
    )


@pytest.fixture
def mock_cursor():
    """Create a mock database cursor for testing."""
    cursor = MagicMock()
    cursor.fetchone.return_value = (1,)  # Default FileId
    return cursor


@pytest.fixture
def env_clean():
    """Clean up environment variables for isolated testing."""
    env_vars = {
        "DB_SERVER",
        "DB_DATABASE",
        "DB_AUTH_MODE",
        "DB_UID",
        "DB_PWD",
        "DB_DRIVER",
        "DB_ENCRYPT",
        "DB_TRUST_SERVER_CERTIFICATE",
        "DB_CONNECTION_TIMEOUT",
        "PBIX_FOLDER",
        "PBIX_ON_DISK",
    }
    original = {var: os.getenv(var) for var in env_vars}
    for var in env_vars:
        os.environ.pop(var, None)
    yield
    for var, val in original.items():
        if val is not None:
            os.environ[var] = val
        else:
            os.environ.pop(var, None)
