"""Delete the two spreadsheet tabs explicitly retired from the PBJ dashboard."""
from __future__ import annotations

import json
import os

import gspread
from google.oauth2.service_account import Credentials
from gspread.exceptions import WorksheetNotFound

TARGET_TABS = ("REKAP_JENIS", "REKAP_RUP_REALISASI")
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def main() -> int:
    secret = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    spreadsheet_id = os.getenv("GOOGLE_SPREADSHEET_ID", "").strip()
    if not secret or not spreadsheet_id:
        raise RuntimeError("Konfigurasi Google Sheets belum tersedia.")

    credentials = Credentials.from_service_account_info(
        json.loads(secret), scopes=SCOPES
    )
    client = gspread.authorize(credentials)
    spreadsheet = client.open_by_key(spreadsheet_id)

    deleted = []
    already_absent = []
    for title in TARGET_TABS:
        try:
            worksheet = spreadsheet.worksheet(title)
        except WorksheetNotFound:
            already_absent.append(title)
            continue
        spreadsheet.del_worksheet(worksheet)
        deleted.append(title)

    remaining = [ws.title for ws in spreadsheet.worksheets() if ws.title in TARGET_TABS]
    if remaining:
        raise RuntimeError(f"Tab yang seharusnya dihapus masih ada: {remaining}")

    print({
        "status": "success",
        "spreadsheet_id": spreadsheet_id,
        "deleted": deleted,
        "already_absent": already_absent,
        "verified_remaining": remaining,
    })
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
