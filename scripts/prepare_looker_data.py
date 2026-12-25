"""Populate analytics and dashboard data marts from both INAPROC snapshots."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

import gspread
from google.oauth2.service_account import Credentials

from src.analytics_builder import build_analytics_worksheets
from src.dashboard_builder import build_dashboard_tables
from src.sheets_uploader import apply_worksheet_column_formats
from src.validator import EXPECTED_COLUMNS

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def main() -> int:
    raw_credentials = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    spreadsheet_id = os.getenv("GOOGLE_SPREADSHEET_ID", "").strip()
    if not raw_credentials or not spreadsheet_id:
        raise RuntimeError("Google Sheets credentials or spreadsheet ID are missing.")

    credentials = Credentials.from_service_account_info(
        json.loads(raw_credentials),
        scopes=SCOPES,
    )
    spreadsheet = gspread.authorize(credentials).open_by_key(spreadsheet_id)
    raw_sheet = spreadsheet.worksheet("RAW_REALISASI")
    rows = raw_sheet.get_all_values()
    if not rows or tuple(rows[0]) != EXPECTED_COLUMNS:
        raise RuntimeError("RAW_REALISASI header does not match the validated 19-column schema.")

    records = [
        {column: (row[index] if index < len(row) else "") for index, column in enumerate(EXPECTED_COLUMNS)}
        for row in rows[1:]
        if any(str(value).strip() for value in row)
    ]
    analytics = build_analytics_worksheets(spreadsheet, records)
    dashboard = build_dashboard_tables(spreadsheet)
    column_formatting = apply_worksheet_column_formats(spreadsheet)
    result = {
        "status": "success",
        "analytics": analytics,
        "dashboard": dashboard,
        "column_formatting": column_formatting,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
