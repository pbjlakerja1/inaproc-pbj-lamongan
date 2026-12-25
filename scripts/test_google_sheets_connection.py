"""Read-only connectivity check for the configured Google Sheets service account."""
from __future__ import annotations

import json
import os
import sys
import traceback

import gspread
from google.oauth2.service_account import Credentials

SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]


def main() -> int:
    stage = "read_environment"
    try:
        raw_credentials = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
        spreadsheet_id = os.getenv("GOOGLE_SPREADSHEET_ID", "").strip()

        if not raw_credentials or not spreadsheet_id:
            print(
                "CONFIGURATION_ERROR: GOOGLE_SERVICE_ACCOUNT_JSON or "
                "GOOGLE_SPREADSHEET_ID is missing.",
                file=sys.stderr,
            )
            return 2

        stage = "parse_service_account_json"
        info = json.loads(raw_credentials)
        service_email = info.get("client_email", "")

        stage = "create_google_credentials"
        credentials = Credentials.from_service_account_info(info, scopes=SCOPES)

        stage = "authorize_gspread_client"
        client = gspread.authorize(credentials)

        # Safe diagnostics: email and spreadsheet ID are identifiers, not credentials.
        print(f"SERVICE_ACCOUNT_EMAIL: {service_email}", flush=True)
        print(f"TARGET_SPREADSHEET_ID: {spreadsheet_id}", flush=True)

        stage = "open_spreadsheet_by_id"
        spreadsheet = client.open_by_key(spreadsheet_id)

        stage = "list_worksheets"
        worksheets = spreadsheet.worksheets()
        target_header_names = {
            "RAW_REALISASI",
            "LOG_UPDATE",
            "Realisasi_Terkini",
            "Log_Update",
        }
        target_headers = [
            {"title": sheet.title, "headers": sheet.row_values(1)}
            for sheet in worksheets
            if sheet.title in target_header_names
        ]
        all_tab_headers = [
            {
                "title": sheet.title,
                "headers": sheet.row_values(1),
                "preserve_raw_header": sheet.title.upper().startswith("RAW"),
            }
            for sheet in worksheets
        ]
        tab_occupancy = []
        for sheet in worksheets:
            if sheet.title in {"RAW_REALISASI", "LOG_UPDATE"}:
                rows = sheet.get_all_values()
                occupied_rows = [
                    {
                        "row_number": row_number,
                        "non_empty_cells": sum(
                            1 for value in row if str(value).strip()
                        ),
                    }
                    for row_number, row in enumerate(rows, start=1)
                    if any(str(value).strip() for value in row)
                ]
                tab_occupancy.append(
                    {
                        "title": sheet.title,
                        "returned_rows": len(rows),
                        "rows_with_values": occupied_rows[:15],
                        "last_nonempty_row": (
                            occupied_rows[-1]["row_number"] if occupied_rows else None
                        ),
                    }
                )

        print(
            json.dumps(
                {
                    "status": "connected",
                    "spreadsheet_title": spreadsheet.title,
                    "spreadsheet_id": spreadsheet_id,
                    "service_account": service_email,
                    "worksheets": [
                        {"title": sheet.title, "sheet_id": sheet.id}
                        for sheet in worksheets
                    ],
                    "target_tab_headers": target_headers,
                    "all_tab_headers": all_tab_headers,
                    "target_tab_occupancy": tab_occupancy,
                    "mode": "read_only_no_cells_changed",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    except Exception as exc:
        # Never print credential JSON, access tokens, or private key material.
        print(
            f"GOOGLE_SHEETS_CONNECTION_FAILED at stage={stage}: "
            f"{type(exc).__name__} args={exc.args!r}",
            file=sys.stderr,
        )
        traceback.print_exc(file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
