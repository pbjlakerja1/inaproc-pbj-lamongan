"""Refresh RUP data and RUP-vs-realization tables in Google Sheets."""
from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv

from src.extractor import download_rup_csv
from src.rup_pipeline import publish_rup_csv_to_google_sheets


def main() -> int:
    load_dotenv()
    year = int(os.getenv("INAPROC_TAHUN", "2026"))
    agency_type = os.getenv("INAPROC_JENIS_KLPD", "4")
    agency_code = os.getenv("INAPROC_INSTANSI", "D174")
    expected_agency = os.getenv("INAPROC_EXPECTED_AGENCY", "KAB. LAMONGAN")
    timestamp = datetime.now(ZoneInfo("Asia/Jakarta")).strftime("%Y%m%d-%H%M%S")
    output_path = Path(os.getenv("OUTPUT_DIR", "data")) / f"rup_{year}_{agency_code}_{timestamp}.csv"
    downloaded = download_rup_csv(
        year=year,
        agency_type=agency_type,
        agency_code=agency_code,
        output_path=output_path,
        headless=os.getenv("HEADLESS", "false").lower() not in {"0", "false", "no"},
    )
    result = publish_rup_csv_to_google_sheets(
        downloaded,
        expected_year=year,
        expected_agency=expected_agency,
    )
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
