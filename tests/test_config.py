import os
import pytest
from config import _get_bool, load_settings, Settings


class TestGetBool:
    """Tests for the _get_bool helper function."""

    def test_get_bool_true_values(self):
        """Test that '1', 'true', 'yes', 'y' all return True."""
        for value in ["1", "true", "True", "TRUE", "yes", "Yes", "y", "Y"]:
            assert _get_bool("TEST_VAR", False) is False  # Default when not set
            os.environ["TEST_VAR"] = value
            assert _get_bool("TEST_VAR") is True
            os.environ.pop("TEST_VAR")

    def test_get_bool_false_values(self):
        """Test that other values return False."""
        for value in ["0", "false", "no", "n", ""]:
            os.environ["TEST_VAR"] = value
            assert _get_bool("TEST_VAR") is False
            os.environ.pop("TEST_VAR")

    def test_get_bool_default_when_unset(self):
        """Test that default value is returned when env var is not set."""
        os.environ.pop("TEST_VAR", None)
        assert _get_bool("TEST_VAR", False) is False
        assert _get_bool("TEST_VAR", True) is True

    def test_get_bool_handles_whitespace(self):
        """Test that whitespace is properly stripped."""
        os.environ["TEST_VAR"] = "  true  "
        assert _get_bool("TEST_VAR") is True
        os.environ.pop("TEST_VAR")


class TestSettings:
    """Tests for the Settings dataclass."""

    def test_settings_creation_windows_auth(self, mock_settings):
        """Test creating Settings with Windows authentication."""
        assert mock_settings.db_server == "localhost"
        assert mock_settings.db_auth_mode == "windows"
        assert mock_settings.db_uid is None
        assert mock_settings.db_pwd is None

    def test_settings_is_frozen(self, mock_settings):
        """Test that Settings is a frozen dataclass (immutable)."""
        with pytest.raises(AttributeError):
            mock_settings.db_server = "newhost"

    def test_connection_string_windows_auth(self, mock_settings):
        """Test connection string generation for Windows auth."""
        conn_str = mock_settings.connection_string
        assert "Driver={ODBC Driver 18 for SQL Server}" in conn_str
        assert "Server=localhost" in conn_str
        assert "Database=PbixMetadata" in conn_str
        assert "Trusted_Connection=yes" in conn_str
        assert "Encrypt=yes" in conn_str
        assert "TrustServerCertificate=no" in conn_str

    def test_connection_string_sql_auth(self):
        """Test connection string generation for SQL authentication."""
        settings = Settings(
            db_driver="ODBC Driver 18 for SQL Server",
            db_server="localhost",
            db_database="PbixMetadata",
            db_auth_mode="sql",
            db_uid="user123",
            db_pwd="password123",
            db_encrypt=True,
            db_trust_server_certificate=False,
            db_connection_timeout=30,
            pbix_folder=None,
            pbix_on_disk=False,
        )
        conn_str = settings.connection_string
        assert "UID=user123" in conn_str
        assert "PWD=password123" in conn_str
        assert "Trusted_Connection=yes" not in conn_str

    def test_connection_string_missing_credentials_sql_auth(self):
        """Test that SQL auth fails if credentials are missing."""
        settings = Settings(
            db_driver="ODBC Driver 18 for SQL Server",
            db_server="localhost",
            db_database="PbixMetadata",
            db_auth_mode="sql",
            db_uid=None,
            db_pwd=None,
            db_encrypt=True,
            db_trust_server_certificate=False,
            db_connection_timeout=30,
            pbix_folder=None,
            pbix_on_disk=False,
        )
        with pytest.raises(ValueError, match="DB_AUTH_MODE=sql requires"):
            settings.connection_string

    def test_connection_string_driver_formatting(self):
        """Test that driver name is properly formatted in connection string."""
        settings = Settings(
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
        conn_str = settings.connection_string
        # Should not have double braces
        assert "{{" not in conn_str
        assert "}}" not in conn_str
        assert "Driver={ODBC Driver 18 for SQL Server}" in conn_str

    def test_connection_string_with_encrypt_options(self):
        """Test connection string with various encryption options."""
        # With encryption and trust
        settings1 = Settings(
            db_driver="ODBC Driver 18 for SQL Server",
            db_server="localhost",
            db_database="PbixMetadata",
            db_auth_mode="windows",
            db_uid=None,
            db_pwd=None,
            db_encrypt=True,
            db_trust_server_certificate=True,
            db_connection_timeout=30,
            pbix_folder=None,
            pbix_on_disk=False,
        )
        assert "Encrypt=yes" in settings1.connection_string
        assert "TrustServerCertificate=yes" in settings1.connection_string

        # Without encryption
        settings2 = Settings(
            db_driver="ODBC Driver 18 for SQL Server",
            db_server="localhost",
            db_database="PbixMetadata",
            db_auth_mode="windows",
            db_uid=None,
            db_pwd=None,
            db_encrypt=False,
            db_trust_server_certificate=False,
            db_connection_timeout=30,
            pbix_folder=None,
            pbix_on_disk=False,
        )
        assert "Encrypt=no" in settings2.connection_string


class TestLoadSettings:
    """Tests for the load_settings function."""

    def test_load_settings_missing_server(self, env_clean):
        """Test that load_settings fails without DB_SERVER."""
        with pytest.raises(ValueError, match="DB_SERVER is required"):
            load_settings()

    def test_load_settings_invalid_auth_mode(self, env_clean):
        """Test that load_settings fails with invalid auth mode."""
        os.environ["DB_SERVER"] = "localhost"
        os.environ["DB_AUTH_MODE"] = "invalid"
        with pytest.raises(ValueError, match="DB_AUTH_MODE must be"):
            load_settings()

    def test_load_settings_defaults(self, env_clean):
        """Test load_settings with only required env vars."""
        os.environ["DB_SERVER"] = "testserver"
        settings = load_settings()
        assert settings.db_server == "testserver"
        assert settings.db_database == "PbixMetadata"
        assert settings.db_auth_mode == "windows"
        assert settings.db_encrypt is True
        assert settings.db_trust_server_certificate is False
        assert settings.db_connection_timeout == 30

    def test_load_settings_custom_values(self, env_clean):
        """Test load_settings with custom environment variables."""
        os.environ["DB_SERVER"] = "myserver"
        os.environ["DB_DATABASE"] = "CustomDB"
        os.environ["DB_AUTH_MODE"] = "sql"
        os.environ["DB_UID"] = "user"
        os.environ["DB_PWD"] = "pass"
        os.environ["DB_ENCRYPT"] = "false"
        os.environ["DB_TRUST_SERVER_CERTIFICATE"] = "true"
        os.environ["DB_CONNECTION_TIMEOUT"] = "60"
        os.environ["PBIX_FOLDER"] = "C:\\reports"
        os.environ["PBIX_ON_DISK"] = "true"

        settings = load_settings()
        assert settings.db_server == "myserver"
        assert settings.db_database == "CustomDB"
        assert settings.db_auth_mode == "sql"
        assert settings.db_uid == "user"
        assert settings.db_pwd == "pass"
        assert settings.db_encrypt is False
        assert settings.db_trust_server_certificate is True
        assert settings.db_connection_timeout == 60
        assert settings.pbix_folder == "C:\\reports"
        assert settings.pbix_on_disk is True

    def test_load_settings_auth_mode_case_insensitive(self, env_clean):
        """Test that auth mode is case-insensitive."""
        os.environ["DB_SERVER"] = "localhost"
        os.environ["DB_AUTH_MODE"] = "WINDOWS"
        settings = load_settings()
        assert settings.db_auth_mode == "windows"

        os.environ["DB_AUTH_MODE"] = "SQL"
        os.environ["DB_UID"] = "user"
        os.environ["DB_PWD"] = "pass"
        settings = load_settings()
        assert settings.db_auth_mode == "sql"
