"""Read-only diagnostic: inspect raw OPD labels and their frequency."""
from __future__ import annotations
import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import gspread
from google.oauth2.service_account import Credentials

def main():
    info = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    sheet_id = os.environ["GOOGLE_SPREADSHEET_ID"]
    creds = Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"]
    )
    sh = gspread.authorize(creds).open_by_key(sheet_id)
    ws = sh.worksheet("RAW_REALISASI")
    rows = ws.get_all_values()
    headers = rows[0]
    index = headers.index("nama_satuan_kerja")
    counts = Counter(row[index].strip() if index < len(row) else "" for row in rows[1:])
    output = [{"nama_satuan_kerja": name, "jumlah": count}
              for name, count in counts.most_common()]
    print(json.dumps({"distinct_names": len(counts), "samples": output[:250]},
                     ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
