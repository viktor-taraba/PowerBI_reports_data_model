# PowerBI Reports Data Model Extractor

A Python tool for extracting Power BI report structure and model metadata from `.pbix` files and persisting them in a SQL Server database. **No actual data rows are extracted** — only model structure and metadata.

## Overview

This project provides two complementary utilities:

1. **`extract_pbix_to_sql.py`** — Full model extraction to SQL Server
   - Tables, columns, and data types
   - DAX measures and calculated tables
   - Power Query (M) code and parameters
   - Model relationships with cardinality
   - Row-Level Security (RLS) definitions
   - Generic metadata as key/value pairs
   - Full JSON dumps for version resilience

2. **`extract_pbix_layout_draft.py`** — Report layout analysis (lightweight)
   - Report structure and page definitions
   - Visual elements and their positions
   - Data mappings (measures, dimensions, axes)
   - Report metadata (creation version, theme)
   - JSON output with draft tracking

## Features

- ✅ Recursive folder scanning for `.pbix` files
- ✅ UTF-16-LE JSON parsing from Power BI archives
- ✅ SQL Server integration with transaction safety
- ✅ Deduplication and change tracking via file hash
- ✅ Error resilience (handles live connections, missing models)
- ✅ Colored logging with structured event tracking
- ✅ Memory-mapped mode for very large models
- ✅ Pattern matching for selective processing

## Requirements

- **Python** 3.13+ (see `.python-version`)
- **SQL Server** 2017+ (local or remote)
- **Dependencies** (managed via `uv`):
  - `pbixray>=0.15.0` — Power BI model extraction
  - `pandas>=3.0.3` — data handling
  - `pyodbc>=5.3.0` — SQL Server connections
  - `python-dotenv>=1.2.2` — environment configuration

## Quick Start

### 1. Environment Setup

```bash
# Activate virtual environment
.venv\Scripts\Activate.ps1

# Copy environment template and configure
cp .env.example .env
# Edit .env with your SQL Server details:
#   DB_SERVER=your-server
#   DB_DATABASE=PbixMetadata
#   DB_AUTH_MODE=windows
#   PBIX_FOLDER=D:\PowerBI\Reports
```

### 2. Initialize Database

```sql
-- Run schema.sql against your SQL Server instance once
sqlcmd -S your-server -d master -i schema.sql
```

### 3. Extract Model Metadata

```powershell
# From .env folder
python extract_pbix_to_sql.py

# Or with explicit folder
python extract_pbix_to_sql.py --folder "D:\PowerBI\Reports" --on-disk

# With pattern filter (e.g., "Sales*.pbix")
python extract_pbix_to_sql.py --folder "D:\Reports" --pattern "Sales*.pbix"
```

### 4. Extract Report Layout (Optional)

```powershell
# Generate JSON report structure
python extract_pbix_layout_draft.py "reports/Sales Report.pbix"

# With custom output
python extract_pbix_layout_draft.py "reports/Sales Report.pbix" "output/metadata.json"
```

## Architecture

### Database Schema

11 tables in `PbixMetadata` database:

| Table | Purpose |
|-------|---------|
| `dbo.PbixFiles` | File tracking, scan status, errors |
| `dbo.ModelTables` | Tables in the data model |
| `dbo.ModelColumns` | Columns with data types and flags |
| `dbo.DaxMeasures` | DAX measure definitions |
| `dbo.DaxCalculatedTables` | DAX-defined calculated tables |
| `dbo.PowerQueries` | Power Query (M) code per table |
| `dbo.MParameters` | M parameters and values |
| `dbo.ModelRelationships` | Relationships with cardinality |
| `dbo.ModelRLS` | Row-Level Security definitions |
| `dbo.ModelMetadata` | Generic key/value metadata |
| `dbo.ModelRawExtracts` | Full JSON dumps (safety fallback) |

All child tables cascade-delete on file removal for data consistency.

### Key Implementation Details

- **Path hashing**: `dbo.PbixFiles` is keyed on SHA-256 hash of file path (paths too wide for unique index)
- **Deduplication**: Child records cleared before re-scan to prevent duplicates on file updates
- **Error handling**: Explicit handling for `LiveConnectionError`, `NoEmbeddedModelError`, and generic failures
- **Fast inserts**: `fast_executemany=True` with type-inference workarounds for pyodbc
- **Colored logging**: `ColoredFormatter` provides visual event classification (START, OK, ERROR, etc.)

## Example Reports

Sample `.pbix` files for testing:

- [Microsoft Power BI Desktop Samples](https://github.com/microsoft/powerbi-desktop-samples/tree/main/Sample%20Reports)
- [Microsoft New Service Samples](https://github.com/microsoft/powerbi-desktop-samples/tree/main/new-power-bi-service-samples)
- [Balaaji Shanmugam PowerBI Projects](https://github.com/iBalajiShanmugam/Powerbi/tree/main/projects)
- [ZebraBI Templates](https://zebrabi.com/templates/)
- [Dashboard Design Files](https://github.com/Dashboard-Design/Power-BI-Design-Files/tree/main/Full%20Dashboards)

## Configuration

See `CLAUDE.md` for detailed component documentation, environment variables, and contributor guidelines.

## Testing

A comprehensive test suite with 60 tests covering configuration, extraction, and layout utilities.

### Running Tests

Install test dependencies:
```bash
uv pip install -e ".[dev]"
# or
pip install -e ".[dev]"
```

Run all tests:
```bash
pytest
```

Run with coverage report:
```bash
pytest --cov=. --cov-report=html
```

Run specific test module:
```bash
pytest tests/test_config.py -v
```

### Test Coverage

- **Configuration** (16 tests): Environment parsing, settings validation, connection strings
- **Extraction** (28 tests): File hashing, JSON conversion, batch inserts, logging
- **Layout extraction** (16 tests): Zip parsing, JSON extraction, layout analysis

See `tests/README.md` for detailed test documentation and guidelines for writing new tests.

## License

This project is provided as-is for internal use.

## Contributing

Contributions welcome. See `CLAUDE.md` for architecture notes and code patterns.