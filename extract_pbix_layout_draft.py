#!/usr/bin/env python3
r"""
Extract complete Power BI layout and metadata information from .pbix files.
Saves all extracted data as JSON for analysis and documentation.

Usage:
    python extract_pbix_layout.py <pbix_file> [output_file]
    python extract_pbix_layout.py reports/AdventureWorks\ Report.pbix
    python extract_pbix_layout.py reports/Sales.pbix output/sales_metadata.json
"""

import json
import logging
import sys
import zipfile
import argparse
from pathlib import Path
from typing import Any, Dict, List, Optional, Union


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
log = logging.getLogger("pbix_layout_extractor")
if log.handlers:
    log.handlers[0].setFormatter(ColoredFormatter("%(asctime)s [%(message)s"))
else:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(ColoredFormatter("%(asctime)s [%(message)s"))
    log.addHandler(handler)


class PbixLayoutExtractor:
    """Extract layout and metadata from Power BI .pbix files."""

    def __init__(self, pbix_path: Union[str, Path]):
        self.pbix_path = Path(pbix_path)
        if not self.pbix_path.exists():
            raise FileNotFoundError(f"File not found: {pbix_path}")
        if self.pbix_path.suffix.lower() != ".pbix":
            raise ValueError(f"File must be .pbix, got: {pbix_path.suffix}")

    def _extract_json_from_zip(self, zip_path: str) -> Optional[Dict[str, Any]]:
        """Extract a JSON file from the pbix zip archive."""
        try:
            with zipfile.ZipFile(self.pbix_path, "r") as zip_ref:
                if zip_path not in zip_ref.namelist():
                    return None

                with zip_ref.open(zip_path) as f:
                    content = f.read()
                    try:
                        decoded = content.decode("utf-16-le")
                    except:
                        decoded = content.decode("utf-8")
                    return json.loads(decoded)
        except Exception as e:
            log.warning(f"Could not extract {zip_path}: {e}", extra={'kind': 'ERROR'})
            return None

    def _extract_raw_file(self, zip_path: str) -> Optional[str]:
        """Extract a raw text file from the pbix zip archive."""
        try:
            with zipfile.ZipFile(self.pbix_path, "r") as zip_ref:
                if zip_path not in zip_ref.namelist():
                    return None
                with zip_ref.open(zip_path) as f:
                    content = f.read()
                    try:
                        return content.decode("utf-16-le")
                    except:
                        return content.decode("utf-8")
        except Exception as e:
            log.warning(f"Could not extract {zip_path}: {e}", extra={'kind': 'ERROR'})
            return None

    def _parse_layout(self, layout_data: Dict) -> Dict[str, Any]:
        """Parse and structure the layout data."""
        sections = layout_data.get("sections", [])
        parsed_sections = []

        for section in sections:
            parsed_section = {
                "id": section.get("id"),
                "name": section.get("name"),
                "displayName": section.get("displayName"),
                "filters": section.get("filters"),
                "ordinal": section.get("ordinal"),
                "elements": [],
            }

            visuals = section.get("visualContainers", [])
            for visual in visuals:
                element = {
                    "id": visual.get("name"),
                    "position": {
                        "x": visual.get("x"),
                        "y": visual.get("y"),
                        "z": visual.get("z"),
                        "width": visual.get("width"),
                        "height": visual.get("height"),
                    },
                }

                # Parse visual configuration
                if visual.get("config"):
                    try:
                        config = (
                            json.loads(visual["config"])
                            if isinstance(visual["config"], str)
                            else visual["config"]
                        )

                        if config.get("name"):
                            element["configName"] = config["name"]

                        if config.get("singleVisual"):
                            vis_config = config["singleVisual"]
                            element["type"] = vis_config.get("visualType")

                            # Extract projections (data mappings)
                            projections = vis_config.get("projections", {})
                            if projections:
                                element["dataMappings"] = {}
                                for proj_type, proj_items in projections.items():
                                    if proj_items:
                                        element["dataMappings"][proj_type] = [
                                            item.get("queryRef") for item in proj_items
                                        ]

                            # Extract aggregation functions if present
                            if vis_config.get("aggregates"):
                                element["aggregates"] = vis_config.get("aggregates")

                            # Extract visual properties
                            if vis_config.get("objects"):
                                element["properties"] = vis_config.get("objects")

                    except Exception as e:
                        log.warning(f"Could not parse config: {e}", extra={'kind': 'ERROR'})

                parsed_section["elements"].append(element)

            parsed_sections.append(parsed_section)

        return {
            "theme": layout_data.get("theme"),
            "id": layout_data.get("id"),
            "sections": parsed_sections,
            "totalElements": sum(len(s["elements"]) for s in parsed_sections),
            "totalSections": len(parsed_sections),
        }

    def _extract_metadata(self) -> Dict[str, Any]:
        """Extract metadata from archive."""
        try:
            with zipfile.ZipFile(self.pbix_path, "r") as zip_ref:
                file_list = zip_ref.namelist()
                return {
                    "files": file_list,
                    "fileCount": len(file_list),
                }
        except Exception as e:
            log.warning(f"Could not extract metadata: {e}", extra={'kind': 'ERROR'})
            return {}

    def extract_all(self) -> Dict[str, Any]:
        """Extract all available information from the pbix file."""
        log.info(f"Processing: {self.pbix_path.name}", extra={'kind': 'START'})

        # Extract layout
        log.info("Extracting layout...", extra={'kind': 'INSERT'})
        layout_data = self._extract_json_from_zip("Report/Layout")
        layout_parsed = self._parse_layout(layout_data) if layout_data else {}

        # Extract Metadata to get CreatedFromRelease
        log.info("Extracting metadata...", extra={'kind': 'INSERT'})
        pbix_metadata = self._extract_json_from_zip("Metadata")
        created_from_release = pbix_metadata.get("CreatedFromRelease") if pbix_metadata else None

        # Build complete result
        result = {
            "sourceFile": str(self.pbix_path),
            "fileName": self.pbix_path.name,
            "createdFromRelease": created_from_release,
            "layout": layout_parsed,
        }

        log.info("Extraction complete", extra={'kind': 'OK'})
        return result


def main():
    parser = argparse.ArgumentParser(
        description="Extract Power BI report layout and metadata as JSON",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=r"""
Examples:
  # Extract and print to console
  python extract_pbix_layout.py reports/AdventureWorks\ Report.pbix

  # Extract and save to file
  python extract_pbix_layout.py reports/Sales.pbix output/sales_metadata.json

  # Process all pbix files in a folder
  for file in reports/*.pbix; do
    python extract_pbix_layout.py "$file" "output/$(basename "$file" .pbix)_metadata.json"
  done
        """,
    )

    parser.add_argument("pbix_file", help="Path to .pbix file")
    parser.add_argument(
        "output_file",
        nargs="?",
        help="Output JSON file (default: auto-generated from pbix name)",
    )
    parser.add_argument(
        "--pretty", action="store_true", help="Pretty-print JSON output (default)"
    )
    parser.add_argument(
        "--compact", action="store_true", help="Compact JSON output (one line)"
    )

    args = parser.parse_args()

    try:
        # Extract data
        extractor = PbixLayoutExtractor(args.pbix_file)
        data = extractor.extract_all()

        # Determine output file
        if args.output_file:
            output_path = Path(args.output_file)
        else:
            pbix_path = Path(args.pbix_file)
            output_path = pbix_path.parent / f"{pbix_path.stem}_metadata_draft.json"

        # Determine JSON formatting
        if args.compact:
            json_output = json.dumps(data, separators=(",", ":"))
        else:
            json_output = json.dumps(data, indent=2, ensure_ascii=False)

        # Save to file
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json_output, encoding="utf-8")

        log.info(f"Output saved to: {output_path}", extra={'kind': 'FINISH'})
        log.info(f"Sections: {data['layout'].get('totalSections', 0)}, Elements: {data['layout'].get('totalElements', 0)}", extra={'kind': 'OK'})

        # Also print to stdout for piping
        print(json_output)

    except Exception as e:
        log.error(f"Error: {e}", extra={'kind': 'FAIL'})
        sys.exit(1)


if __name__ == "__main__":
    main()
