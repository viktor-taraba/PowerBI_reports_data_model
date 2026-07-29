import argparse
import hashlib
import json
import logging
import sys
import traceback
from pathlib import Path
from typing import Optional
import pandas as pd
import pyodbc
import config

try:
    from pbixray import PBIXRay, LiveConnectionError, NoEmbeddedModelError
except ImportError:
    print("pbixray is not installed. Run: pip install pbixray", file=sys.stderr)
    raise


class ColoredFormatter(logging.Formatter):
    COLORS = {
        'START': '\033[94m',      # blue
        'OK': '\033[92m',         # green
        'FINISH': '\033[92m',     # green
        'ERROR': '\033[91m',      # red
        'LIVE': '\033[93m',       # yellow
        'NOMODEL': '\033[93m',    # yellow
        'FAIL': '\033[91m',       # red
        'INSERT': '\033[96m',     # cyan
        'DELETE': '\033[96m',     # cyan
    }
    RESET = '\033[0m'

    def format(self, record):
        kind = record.__dict__.get('kind', 'INFO')
        color = self.COLORS.get(kind, '')
        if color:
            record.msg = f"{color}{record.msg}{self.RESET}"
        return super().format(record)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger("pbix_extractor")
if log.handlers:
    log.handlers[0].setFormatter(ColoredFormatter("%(asctime)s [%(message)s"))


# Helpers
def sha256_of_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute SHA-256 of a file for dedup / change-detection purposes."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def df_to_json(df: Optional[pd.DataFrame]) -> Optional[str]:
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return None
    # default=str handles Timestamps / other non-JSON-native types
    return json.dumps(df.to_dict(orient="records"), default=str)


def safe_executemany(cursor, query: str, rows: list):
    """
    Bypasses pyodbc batch type inference bugs with fast_executemany.
    Scans ahead to find the true data type of each column and forces
    pyodbc to use it, preventing it from incorrectly guessing 'float'
    when the first row contains a None.
    """
    if not rows:
        return
    num_cols = len(rows[0])
    
    try:
        sizes = []
        for col_idx in range(num_cols):
            # Find the first non-None value in this column across all rows
            val = next((r[col_idx] for r in rows if r[col_idx] is not None), None)
            if isinstance(val, str):
                # Force string binding (0 length hints at max/varchar(max))
                sizes.append((pyodbc.SQL_WVARCHAR, 0, 0))
            elif isinstance(val, bool):
                sizes.append(pyodbc.SQL_BIT)
            elif isinstance(val, int):
                sizes.append(pyodbc.SQL_BIGINT)
            elif isinstance(val, float):
                sizes.append(pyodbc.SQL_FLOAT)
            else:
                # If the column is completely empty across ALL rows
                sizes.append(None)
        cursor.setinputsizes(sizes)
    except Exception:
        pass

    try:
        cursor.executemany(query, rows)
    finally:
        # Passing an array of `None`s tells pyodbc to forget our forced sizes
        # and go back to normal behavior for the next cursor.execute() call.
        try:
            cursor.setinputsizes([None] * num_cols)
        except Exception:
            pass


# SQL insert helpers
def insert_file_record(cursor, file_path: Path) -> int:
    """Upsert keyed on the persisted hash of FilePath (FilePathHash), since
    FilePath itself is too wide (NVARCHAR(1024)) to carry a unique index."""
    stat = file_path.stat()
    path_str = str(file_path)
    cursor.execute(
        """
        MERGE dbo.PbixFiles AS target
        USING (SELECT CONVERT(VARBINARY(32), HASHBYTES('SHA2_256', ?)) AS FilePathHash) AS src
        ON target.FilePathHash = src.FilePathHash
        WHEN MATCHED THEN
            UPDATE SET FileName = ?, FilePath = ?, FileSizeBytes = ?, FileHash = ?,
                       ScanStartedAt = SYSDATETIME(), ScanFinishedAt = NULL,
                       Status = 'Pending', ErrorMessage = NULL
        WHEN NOT MATCHED THEN
            INSERT (FileName, FilePath, FileSizeBytes, FileHash, Status)
            VALUES (?, ?, ?, ?, 'Pending')
        OUTPUT inserted.FileId;
        """,
        path_str,
        file_path.name,
        path_str,
        stat.st_size,
        sha256_of_file(file_path),
        file_path.name,
        path_str,
        stat.st_size,
        sha256_of_file(file_path),
    )
    file_id = cursor.fetchone()[0]
    return file_id


def finalize_file_record(cursor, file_id: int, status: str, error_message: Optional[str] = None):
    cursor.execute(
        """
        UPDATE dbo.PbixFiles
        SET Status = ?, ErrorMessage = ?, ScanFinishedAt = SYSDATETIME()
        WHERE FileId = ?
        """,
        status,
        error_message,
        file_id,
    )


def clear_previous_extract(cursor, file_id: int):
    """Wipe any previously loaded child rows for this file so re-running
    the script on an updated .pbix doesn't duplicate data."""
    for table in (
        "ModelColumns", "ModelTables", "DaxMeasures", "DaxCalculatedTables",
        "PowerQueries", "MParameters", "ModelRelationships", "ModelRLS",
        "ModelMetadata", "ModelRawExtracts",
    ):
        cursor.execute(f"DELETE FROM dbo.{table} WHERE FileId = ?", file_id)


def insert_tables_and_columns(cursor, file_id: int, model: PBIXRay):
    schema_df = model.schema
    table_names = list(model.tables) if model.tables is not None else []

    # Get calculated table names
    calc_table_names = set()
    dax_tables_df = model.dax_tables
    if isinstance(dax_tables_df, pd.DataFrame) and not dax_tables_df.empty:
        calc_table_names = set(dax_tables_df["Name"].tolist())

    for t in table_names:
        cursor.execute(
            """
            INSERT INTO dbo.ModelTables (FileId, TableName, IsCalculatedTable)
            VALUES (?, ?, ?)
            """,
            file_id, t, 1 if t in calc_table_names else 0,
        )

    if isinstance(schema_df, pd.DataFrame) and not schema_df.empty:
        rows = []
        for _, r in schema_df.iterrows():
            rows.append((
                file_id,
                r["TableName"],
                r["ColumnName"],
                str(r["PandasDataType"]) if not pd.isna(r["PandasDataType"]) else None,
                bool(r["IsHidden"]) if not pd.isna(r["IsHidden"]) else None,
                bool(r["IsKey"]) if not pd.isna(r["IsKey"]) else None,
                str(r["SortByColumn"]) if not pd.isna(r["SortByColumn"]) else None,
            ))
        safe_executemany(
            cursor,
            """
            INSERT INTO dbo.ModelColumns
                (FileId, TableName, ColumnName, DataType, IsHidden, IsKey, SortByColumn)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )


def insert_dax_measures(cursor, file_id: int, model: PBIXRay):
    df = model.dax_measures
    if not isinstance(df, pd.DataFrame) or df.empty:
        return

    rows = []
    for _, r in df.iterrows():
        rows.append((
            file_id,
            r.get("Table"),
            r["Name"],
            r.get("Expression"),
            str(r["FormatString"]) if not pd.isna(r.get("FormatString")) else None,
            bool(r["IsHidden"]) if not pd.isna(r.get("IsHidden")) else None,
            str(r.get("Description")) if not pd.isna(r.get("Description")) else None,
        ))
    safe_executemany(
        cursor,
        """
        INSERT INTO dbo.DaxMeasures
            (FileId, TableName, MeasureName, Expression, FormatString, IsHidden, Description)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def insert_dax_calculated_tables(cursor, file_id: int, model: PBIXRay):
    df = model.dax_tables
    if not isinstance(df, pd.DataFrame) or df.empty:
        return
    rows = [(file_id, r["Name"], r.get("Expression")) for _, r in df.iterrows()]
    safe_executemany(
        cursor,
        "INSERT INTO dbo.DaxCalculatedTables (FileId, TableName, Expression) VALUES (?, ?, ?)",
        rows,
    )


def insert_power_query(cursor, file_id: int, model: PBIXRay):
    df = model.power_query
    if not isinstance(df, pd.DataFrame) or df.empty:
        return
    rows = [(file_id, r["Name"], r.get("Expression")) for _, r in df.iterrows()]
    safe_executemany(
        cursor,
        "INSERT INTO dbo.PowerQueries (FileId, TableName, Expression) VALUES (?, ?, ?)",
        rows,
    )


def insert_m_parameters(cursor, file_id: int, model: PBIXRay):
    df = model.m_parameters
    if not isinstance(df, pd.DataFrame) or df.empty:
        return

    rows = []
    for _, r in df.iterrows():
        rows.append((
            file_id,
            r["Name"],
            str(r.get("Description")) if not pd.isna(r.get("Description")) else None,
            r.get("Expression"),
            r.get("ModifiedTime"),
        ))
    safe_executemany(
        cursor,
        """
        INSERT INTO dbo.MParameters (FileId, ParameterName, Description, Expression, ModifiedTime)
        VALUES (?, ?, ?, ?, ?)
        """,
        rows,
    )


def insert_relationships(cursor, file_id: int, model: PBIXRay):
    df = model.relationships
    if not isinstance(df, pd.DataFrame) or df.empty:
        return

    rows = []
    for _, r in df.iterrows():
        rows.append((
            file_id,
            r["FromTableName"],
            r["FromColumnName"],
            r["ToTableName"],
            r["ToColumnName"],
            str(r["Cardinality"]) if not pd.isna(r["Cardinality"]) else None,
            str(r["CrossFilterDirection"]) if not pd.isna(r.get("CrossFilterDirection")) else None,
            bool(r["IsActive"]) if not pd.isna(r.get("IsActive")) else None,
        ))
    safe_executemany(
        cursor,
        """
        INSERT INTO dbo.ModelRelationships
            (FileId, FromTable, FromColumn, ToTable, ToColumn, Cardinality, CrossFilterDirection, IsActive)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def insert_rls(cursor, file_id: int, model: PBIXRay):
    df = model.rls
    if not isinstance(df, pd.DataFrame) or df.empty:
        return

    rows = []
    for _, r in df.iterrows():
        rows.append((
            file_id,
            r["TableName"],
            r["RoleName"],
            str(r.get("RoleDescription")) if not pd.isna(r.get("RoleDescription")) else None,
            str(r.get("FilterExpression")) if not pd.isna(r.get("FilterExpression")) else None,
            str(r.get("State")) if not pd.isna(r.get("State")) else None,
            str(r.get("MetadataPermission")) if not pd.isna(r.get("MetadataPermission")) else None,
        ))
    safe_executemany(
        cursor,
        """
        INSERT INTO dbo.ModelRLS
            (FileId, TableName, RoleName, RoleDescription, FilterExpression, State, MetadataPermission)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def insert_generic_metadata(cursor, file_id: int, model: PBIXRay):
    meta = getattr(model, "metadata", None)
    rows = []
    if isinstance(meta, pd.DataFrame) and not meta.empty:
        for _, r in meta.iterrows():
            key = "unknown"
            value = None
            # Try to extract key from available columns
            for col in ["Key", "Name", "MetadataKey"]:
                if col in r.index and not pd.isna(r[col]):
                    key = str(r[col])
                    break
            # Try to extract value from available columns
            for col in ["Value", "MetadataValue"]:
                if col in r.index and not pd.isna(r[col]):
                    value = str(r[col])
                    break
            rows.append((file_id, key, value))
    elif isinstance(meta, dict):
        for k, v in meta.items():
            rows.append((file_id, str(k), str(v)))
    if rows:
        safe_executemany(
            cursor,
            "INSERT INTO dbo.ModelMetadata (FileId, MetadataKey, MetadataValue) VALUES (?, ?, ?)",
            rows,
        )


def insert_raw_extracts(cursor, file_id: int, model: PBIXRay):
    """Store a full JSON dump of every relevant dataframe as a safety net,
    so nothing structural is lost even across pbixray version differences."""
    extract_names = [
        "schema", "relationships", "dax_measures", "dax_tables",
        "power_query", "m_parameters", "rls",
    ]
    rows = []
    for name in extract_names:
        df = getattr(model, name, None)
        json_blob = df_to_json(df) if isinstance(df, pd.DataFrame) else None
        if json_blob is not None:
            rows.append((file_id, name, json_blob))
    if rows:
        safe_executemany(
            cursor,
            "INSERT INTO dbo.ModelRawExtracts (FileId, ExtractName, ExtractJson) VALUES (?, ?, ?)",
            rows,
        )


# Per-file processing
def process_file(conn: pyodbc.Connection, file_path: Path, on_disk: bool):
    cursor = conn.cursor()
    file_id = insert_file_record(cursor, file_path)
    conn.commit()

    try:
        clear_previous_extract(cursor, file_id)

        model = PBIXRay(str(file_path), on_disk=on_disk)
        try:
            log.info("START insert_tables_and_columns <- %s", file_path, extra={'kind': 'START'})
            insert_tables_and_columns(cursor, file_id, model)
            log.info("START insert_dax_measures <- %s", file_path, extra={'kind': 'START'})
            insert_dax_measures(cursor, file_id, model)
            log.info("START insert_dax_calculated_tables <- %s", file_path, extra={'kind': 'START'})
            insert_dax_calculated_tables(cursor, file_id, model)
            log.info("START insert_power_query <- %s", file_path, extra={'kind': 'START'})
            insert_power_query(cursor, file_id, model)
            log.info("START insert_m_parameters <- %s", file_path, extra={'kind': 'START'})
            insert_m_parameters(cursor, file_id, model)
            log.info("START insert_relationships <- %s", file_path, extra={'kind': 'START'})
            insert_relationships(cursor, file_id, model)
            log.info("START insert_rls <- %s", file_path, extra={'kind': 'START'})
            insert_rls(cursor, file_id, model)
            log.info("START insert_generic_metadata <- %s", file_path, extra={'kind': 'START'})
            insert_generic_metadata(cursor, file_id, model)
            log.info("START insert_raw_extracts <- %s", file_path, extra={'kind': 'START'})
            insert_raw_extracts(cursor, file_id, model)
        finally:
            close = getattr(model, "close", None)
            if callable(close):
                close()

        log.info("FINISH finalize_file_record", extra={'kind': 'FINISH'})
        finalize_file_record(cursor, file_id, "Success")
        conn.commit()
        log.info("OK %s", file_path, extra={'kind': 'OK'})
        return True

    except LiveConnectionError as e:
        conn.rollback()
        finalize_file_record(cursor, file_id, "LiveConnection",
                              f"connection_type={e.connection_type}, database={getattr(e, 'database_name', None)}")
        conn.commit()
        log.warning("LIVE %s (thin report, no embedded model: %s)", file_path, e.connection_type, extra={'kind': 'LIVE'})
        return False

    except NoEmbeddedModelError as e:
        conn.rollback()
        finalize_file_record(cursor, file_id, "NoModel", str(e))
        conn.commit()
        log.warning("NOMODEL %s", file_path, extra={'kind': 'NOMODEL'})
        return False

    except Exception as e:
        conn.rollback()
        finalize_file_record(cursor, file_id, "Error", f"{e}\n{traceback.format_exc()}")
        conn.commit()
        log.error("FAIL %s -> %s", file_path, e, extra={'kind': 'FAIL'})
        return False


def main():
    parser = argparse.ArgumentParser(description="Extract PBIX structure/metadata into SQL Server.")
    parser.add_argument("--folder", default=None,
                         help="Root folder to scan recursively for .pbix files "
                              "(defaults to PBIX_FOLDER in .env/environment)")
    parser.add_argument("--on-disk", action="store_true", default=None,
                         help="Use pbixray on_disk=True (memory-mapped) mode for very large models "
                              "(defaults to PBIX_ON_DISK in .env/environment)")
    parser.add_argument("--pattern", default="*.pbix", help="Glob pattern for files (default *.pbix)")
    args = parser.parse_args()

    settings = config.load_settings()

    folder = args.folder or settings.pbix_folder
    if not folder:
        log.error("No folder specified. Pass --folder or set PBIX_FOLDER in .env.")
        sys.exit(1)

    on_disk = settings.pbix_on_disk if args.on_disk is None else args.on_disk

    root = Path(folder)
    if not root.exists():
        log.error("Folder does not exist: %s", root)
        sys.exit(1)

    files = sorted(root.rglob(args.pattern))
    log.info("Found %d file(s) under %s", len(files), root, extra={'kind': 'INFO'})
    if not files:
        return

    conn = pyodbc.connect(settings.connection_string, autocommit=False)
    conn.timeout = settings.db_connection_timeout
    try:
        # speeds up executemany() significantly with recent pyodbc/ODBC drivers
        conn.cursor().fast_executemany = True
    except Exception:
        pass

    success = errors = skipped = 0
    try:
        for i, file_path in enumerate(files, start=1):
            log.info("[%d/%d] Processing %s", i, len(files), file_path.name, extra={'kind': 'INFO'})
            try:
                # Check the boolean returned by process_file
                is_success = process_file(conn, file_path, on_disk)
                if is_success:
                    success += 1
                else:
                    errors += 1
            except Exception:
                # This now only triggers if something completely fatal
                # happens outside of the handled process_file logic
                errors += 1
                log.error("Unhandled error on %s:\n%s", file_path, traceback.format_exc(), extra={'kind': 'ERROR'})
    finally:
        conn.close()

    log.info("Done. success=%d errors=%d total=%d", success, errors, len(files), extra={'kind': 'FINISH'})


if __name__ == "__main__":
    main()