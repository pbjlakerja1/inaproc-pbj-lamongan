"""One-time/manual Google Sheets header formatting entry point."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Make the repository root importable when this file is run by path from Actions.
REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

import gspread
from google.oauth2.service_account import Credentials

from src.sheets_uploader import format_non_raw_worksheet_headers

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def main() -> int:
    raw_credentials = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    spreadsheet_id = os.getenv("GOOGLE_SPREADSHEET_ID", "").strip()
    if not raw_credentials or not spreadsheet_id:
        print(
            "Missing GOOGLE_SERVICE_ACCOUNT_JSON or GOOGLE_SPREADSHEET_ID.",
            file=sys.stderr,
        )
        return 2

    try:
        info = json.loads(raw_credentials)
        credentials = Credentials.from_service_account_info(info, scopes=SCOPES)
        client = gspread.authorize(credentials)
        spreadsheet = client.open_by_key(spreadsheet_id)
        result = format_non_raw_worksheet_headers(spreadsheet)
        print(
            json.dumps(
                {
                    "status": "success",
                    "spreadsheet_title": spreadsheet.title,
                    "spreadsheet_id": spreadsheet_id,
                    "header_formatting": result,
                },
                ensure_ascii=False,
                indent=2,
            ),
            flush=True,
        )
        return 0
    except Exception as exc:
        # Do not print credentials or private key material.
        print(
            f"HEADER_FORMATTING_FAILED: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
