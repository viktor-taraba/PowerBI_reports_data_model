# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**powerbi-reports-data-model** extracts Power BI model structure and metadata from `.pbix` files and persists them in a SQL Server database. Only model structure and metadata are extracted—no actual data rows are stored.

The tool scans a folder recursively for `.pbix` files, uses the `pbixray` package to extract:
- Tables and columns (with data types, key flags, sort-by metadata)
- DAX measures and calculated tables
- Power Query (M) code and M parameters
- Model relationships (with cardinality and cross-filter direction)
- Row-Level Security (RLS) definitions (tables, roles, filter expressions)
- Generic metadata as key/value pairs
- Full JSON dumps of all extracted dataframes as a safety net against pbixray version differences

All metadata is stored in a `PbixMetadata` SQL Server database with a tracking table (`dbo.PbixFiles`) that records file metadata, hash, scan status, and errors.

## Architecture

### Core Components

**`extract_pbix_to_sql.py`** — Main entry point that:
1. Loads configuration from environment variables (via `config.py`)
2. Scans a folder recursively for `.pbix` files matching a glob pattern
3. For each file: creates a `PBIXRay` instance, extracts metadata via helper functions, writes to SQL Server
4. Handles three special cases explicitly:
   - `LiveConnectionError`: thin reports with no embedded model (stored as status `LiveConnection`)
   - `NoEmbeddedModelError`: .pbix with no model data (status `NoModel`)
   - Generic `Exception`: captures full traceback to database (status `Error`)
5. Tracks per-file state via an upsert merge on `dbo.PbixFiles`, keyed on path hash (because paths are too wide for a unique index)
6. Clears child records before re-processing to avoid duplication when .pbix files are updated
7. Provides summary stats (success/error/total counts)

Key functions handle category-specific extraction:
- `insert_tables_and_columns()` — tables, columns, data types, key flags, sort-by metadata
- `insert_dax_measures()`, `insert_dax_calculated_tables()` — DAX definitions
- `insert_power_query()`, `insert_m_parameters()` — Power Query (M) code
- `insert_relationships()` — table relationships with cardinality and cross-filter direction
- `insert_rls()` — Row-Level Security definitions (tables, roles, filter expressions)
- `insert_generic_metadata()` — key/value metadata
- `insert_raw_extracts()` — full JSON dumps

Helper utilities:
- `safe_executemany()` — works around pyodbc's batch type-inference bugs by scanning rows ahead for true column data types and forcing pyodbc to use them
- `df_to_json()` — serializes DataFrames to JSON with special handling for Timestamps
- `ColoredFormatter` — custom logger that colors messages based on event `kind` (START, OK, FINISH, ERROR, LIVE, NOMODEL, FAIL, INSERT, DELETE)

**`config.py`** — Configuration loader:
- Loads from environment variables (with `.env` fallback via `python-dotenv`)
- Returns a frozen `Settings` dataclass
- Constructs pyodbc connection strings with support for Windows auth and SQL auth
- Validates required settings (e.g., `DB_SERVER`) and auth mode at load time

**`extract_pbix_layout_draft.py`** — Report layout extraction (draft utility):
- Extracts Power BI report structure from `.pbix` files without using pbixray
- Parses `Report/Layout` JSON directly from the zip archive (UTF-16-LE encoded)
- Captures: theme, pages, visual elements, element types, positions, and data mappings
- Extracts `CreatedFromRelease` from report Metadata file
- Outputs structured JSON with `_draft` suffix for versioning/draft tracking
- Uses project's `ColoredFormatter` for consistent logging
- Useful for documentation, layout analysis, and visual dependency mapping

Usage:
```powershell
python extract_pbix_layout_draft.py <pbix_file> [output_file]
python extract_pbix_layout_draft.py reports/Sales.pbix output/sales_metadata_draft.json
```

Environment variables:
- `DB_DRIVER` — ODBC driver name (defaults to "ODBC Driver 18 for SQL Server")
- `DB_SERVER` — required; SQL Server instance
- `DB_DATABASE` — database name (defaults to "PbixMetadata")
- `DB_AUTH_MODE` — "sql" or "windows" (defaults to "windows")
- `DB_UID`, `DB_PWD` — required if `DB_AUTH_MODE=sql`
- `DB_ENCRYPT` — bool; enables TLS encryption (defaults to true)
- `DB_TRUST_SERVER_CERTIFICATE` — bool; trusts self-signed certs (defaults to false)
- `DB_CONNECTION_TIMEOUT` — connection timeout in seconds (defaults to 30)
- `PBIX_FOLDER` — root folder to scan recursively (can also be passed via `--folder`)
- `PBIX_ON_DISK` — bool; uses pbixray's memory-mapped mode for very large models (defaults to false)

**`schema.sql`** — SQL Server DDL:
- Creates `PbixMetadata` database (if not present)
- Defines 11 tables:
  - `dbo.PbixFiles` — one row per scanned .pbix file; keyed on path hash
  - `dbo.ModelTables` — tables in the data model
  - `dbo.ModelColumns` — columns per table with data types and flags
  - `dbo.DaxMeasures` — DAX measure definitions
  - `dbo.DaxCalculatedTables` — calculated tables (DAX-defined)
  - `dbo.PowerQueries` — Power Query (M) code per table
  - `dbo.MParameters` — M parameters
  - `dbo.ModelRelationships` — relationships with cardinality and filter direction
  - `dbo.ModelRLS` — Row-Level Security definitions (tables, roles, filter expressions)
  - `dbo.ModelMetadata` — generic key/value metadata
  - `dbo.ModelRawExtracts` — full JSON dumps of extracted dataframes
- All child tables cascade-delete on `FileId`
- Each child table has an index on `FileId` for query performance

## Setup & Environment

1. **Python 3.13+** is required (see `.python-version`)

2. **Dependencies** are managed via `uv` and declared in `pyproject.toml`:
   - `pandas>=3.0.3` — data manipulation
   - `pbixray>=0.15.0` — Power BI model extraction
   - `pyodbc>=5.3.0` — SQL Server connections
   - `python-dotenv>=1.2.2` — environment variable loading from `.env`

3. **Virtual environment** (`.venv/`) is already present; activate it:
   ```powershell
   .venv\Scripts\Activate.ps1
   ```

4. **Configuration**: Copy `.env.example` to `.env` and fill in your database credentials:
   ```
   DB_SERVER=your-sql-server
   DB_DATABASE=PbixMetadata
   DB_AUTH_MODE=windows
   # or for SQL auth:
   # DB_AUTH_MODE=sql
   # DB_UID=username
   # DB_PWD=password
   PBIX_FOLDER=D:\PowerBI\Reports
   PBIX_ON_DISK=false
   ```

5. **Initialize SQL Server**: Run `schema.sql` against your target SQL Server instance once before running the extractor.

## Common Commands

**Run the extractor** on a folder (folder from `.env`):
```powershell
python extract_pbix_to_sql.py
```

**Run with explicit folder and memory-mapped mode** (for very large models):
```powershell
python extract_pbix_to_sql.py --folder "D:\PowerBI\Reports" --on-disk
```

**Run with custom glob pattern** (e.g., only `.pbix` files starting with "Sales"):
```powershell
python extract_pbix_to_sql.py --folder "D:\PowerBI\Reports" --pattern "Sales*.pbix"
```

**Show help**:
```powershell
python extract_pbix_to_sql.py --help
```

**Extract report layout and structure** (draft utility):
```powershell
# Single report
python extract_pbix_layout_draft.py "reports/Sales Report.pbix"

# With explicit output file
python extract_pbix_layout_draft.py "reports/Sales Report.pbix" "output/sales_report_metadata.json"

# Compact JSON output
python extract_pbix_layout_draft.py "reports/Sales Report.pbix" --compact
```

## Key Implementation Details

- **Path hashing**: `dbo.PbixFiles` is uniquely constrained on a SHA-256 hash of `FilePath` (not the path itself) because paths are too wide (NVARCHAR(1024) = 2048 bytes, exceeding the 1700-byte limit for unique index keys). The hash is persisted and used as the merge key.

- **Deduplication on re-run**: Before extracting a `.pbix`, `clear_previous_extract()` deletes all child records for that file. This prevents duplication when the same `.pbix` is scanned multiple times (e.g., after an update).

- **Standard pbixray naming**: All code uses pbixray's standard DataFrame column names directly (e.g., "TableName", "ColumnName", "Name", "Expression"). This assumes the latest version of pbixray; older versions with different column names are not supported.

- **pyodbc type inference workaround**: `safe_executemany()` scans ahead across all rows to find the first non-None value in each column, then uses `cursor.setinputsizes()` to force pyodbc to use the correct SQL type. Without this, pyodbc's automatic type inference can incorrectly guess 'float' when the first row of a column contains None.

- **Error resilience**: Three exception types are handled explicitly and tracked in the database:
  - `LiveConnectionError` — thin reports with no embedded model (status `LiveConnection`)
  - `NoEmbeddedModelError` — missing model data (status `NoModel`)
  - Generic exceptions — full traceback stored (status `Error`)
  - File-level processing errors don't stop the scan; each file is processed independently within a try/finally block.

- **Fast batch inserts**: The connection enables `fast_executemany=True` if the driver supports it, which significantly speeds up batch inserts.

- **Logging with colors**: All events are logged to stdout with timestamps. A custom `ColoredFormatter` colors messages based on the `kind` extra parameter passed to the logger:
  - `START` → blue: extraction operation starting
  - `OK` → green: file successfully processed
  - `FINISH` → green: operation completed
  - `ERROR` → red: unexpected error
  - `LIVE` → yellow: thin report with no embedded model
  - `NOMODEL` → yellow: .pbix with no model data
  - `FAIL` → red: file processing failed
  - `INSERT` → cyan: database insert operation
  - `DELETE` → cyan: database delete operation

## Testing

The project includes a comprehensive test suite with 60 tests across three modules.

**Running Tests**

Install test dependencies:
```powershell
uv pip install -e ".[dev]"
```

Run all tests:
```powershell
pytest
```

Run with coverage:
```powershell
pytest --cov=. --cov-report=html
```

**Test Structure**

- `tests/conftest.py` — Shared pytest fixtures (temp files, mocks, environment cleanup)
- `tests/test_config.py` — Configuration module (16 tests)
  - `_get_bool()` environment variable parsing
  - `Settings` dataclass and connection string generation
  - `load_settings()` validation and defaults
- `tests/test_extract_pbix_to_sql.py` — Main extraction utilities (28 tests)
  - `sha256_of_file()` — file hashing
  - `df_to_json()` — DataFrame serialization with type handling
  - `safe_executemany()` — batch inserts with type inference
  - `ColoredFormatter` — logging with ANSI colors
- `tests/test_extract_pbix_layout_draft.py` — Layout extraction (16 tests)
  - `PbixLayoutExtractor` initialization and file validation
  - JSON extraction from zip archives (UTF-16/UTF-8)
  - Layout parsing and visual element handling

See `tests/README.md` for detailed testing documentation.

**Manual Verification**

To manually verify the extractor works:

1. Ensure `schema.sql` has been run against your target SQL Server instance.
2. Configure a test `.env` with a test database.
3. Run the extractor on a small test folder with a known `.pbix` file.
4. Query the database tables to verify the extracted metadata matches expectations.

## Notes for Contributors

- **New metadata extraction**: To add a new metadata type (e.g., a new pbixray attribute), follow the pattern:
  1. Add a new SQL table to `schema.sql` with a `FileId` foreign key and appropriate columns.
  2. Write an `insert_*` function that extracts the dataframe from the model and uses `safe_executemany()` for batch inserts.
  3. Call it from the main processing loop in `process_file()`.
  4. Optionally add a `DELETE FROM dbo.YourNewTable WHERE FileId = ?` to `clear_previous_extract()`.
  5. Optionally add the extract name to `insert_raw_extracts()` so a JSON fallback is always stored.
  6. Write unit tests in the appropriate test file under `tests/` to ensure the new extraction function handles edge cases.

- **SQL Server compatibility**: The DDL uses standard SQL Server syntax (IDENTITY, MERGE, SYSDATETIME, HASHBYTES). It has been tested on SQL Server 2019+ but should work on 2017+.

- **Credential safety**: Configuration comes from environment variables and `.env` files (which are gitignored). Credentials are never logged or printed to console.
