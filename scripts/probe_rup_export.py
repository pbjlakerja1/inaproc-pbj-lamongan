"""Read-only probe of the public RUP CSV export schema."""
from __future__ import annotations

import csv
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv

from src.extractor import download_rup_csv


def main() -> int:
    load_dotenv()
    year = int(os.getenv("INAPROC_TAHUN", "2026"))
    agency_type = os.getenv("INAPROC_JENIS_KLPD", "4")
    agency_code = os.getenv("INAPROC_INSTANSI", "D174")
    output = Path("data") / f"rup_{year}_{agency_code}_schema_probe.csv"
    downloaded = download_rup_csv(
        year=year,
        agency_type=agency_type,
        agency_code=agency_code,
        output_path=output,
        headless=os.getenv("HEADLESS", "false").lower() not in {"0", "false", "no"},
    )
    with downloaded.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        headers = reader.fieldnames or []
        first_rows = []
        for row in reader:
            first_rows.append({
                key: (value or "")[:120]
                for key, value in list(row.items())[:min(8, len(headers))]
            })
            if len(first_rows) >= 2:
                break
    print(json.dumps({
        "status": "schema_probe_success",
        "source": "INAPROC RUP dashboard UI / Download CSV",
        "file_name": downloaded.name,
        "file_size_bytes": downloaded.stat().st_size,
        "columns_count": len(headers),
        "columns": headers,
        "sample_rows_first_8_columns": first_rows,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
