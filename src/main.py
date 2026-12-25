"""Command-line entry point for a one-off INAPROC UI extraction test."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

from src.extractor import download_realisasi_csv
from src.validator import inspect_csv


def _env_bool(name: str, default: bool = True) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() not in {"0", "false", "no", "off"}


def main() -> int:
    load_dotenv()
    try:
        year = int(os.getenv("INAPROC_TAHUN", "2026"))
    except ValueError:
        print("INAPROC_TAHUN harus berupa angka tahun.", file=sys.stderr)
        return 2

    agency_type = os.getenv("INAPROC_JENIS", "4")
    agency_code = os.getenv("INAPROC_INSTANSI", "D174")
    expected_agency = os.getenv(
        "INAPROC_EXPECTED_AGENCY",
        "KAB. LAMONGAN",
    )
    output_dir = Path(os.getenv("OUTPUT_DIR", "data"))
    timestamp = datetime.now(ZoneInfo("Asia/Jakarta")).strftime(
        "%Y%m%d-%H%M%S"
    )
    output_path = output_dir / (
        f"realisasi_{year}_{agency_code}_{timestamp}.csv"
    )

    try:
        downloaded_file = download_realisasi_csv(
            year=year,
            agency_type=agency_type,
            agency_code=agency_code,
            output_path=output_path,
            headless=_env_bool("HEADLESS", True),
        )
        summary = inspect_csv(
            downloaded_file,
            expected_year=year,
            expected_agency=expected_agency,
        )
        result = {
            "status": "success",
            "source": "INAPROC dashboard UI / Download CSV",
            "file_name": downloaded_file.name,
            "file_size_bytes": downloaded_file.stat().st_size,
            **summary,
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    except Exception as exc:
        print(f"EXTRACTION_FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
