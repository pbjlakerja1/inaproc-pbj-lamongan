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
    clean = sh.worksheet("CLEAN_REALISASI").get_all_values()
    clean_headers = clean[0]
    clean_index = clean_headers.index("Nama Satuan Kerja")
    clean_names = [row[clean_index] if clean_index < len(row) else "" for row in clean[1:]]
    nonempty_names = [name for name in clean_names if name]
    import re
    suffix_violations = [name for name in nonempty_names
                         if re.search(r"\\s+-\\s*(?:[0-9][0-9.]*)?$", name)]
    sorted_ok = nonempty_names == sorted(nonempty_names, key=str.casefold)
    print(json.dumps({
        "raw_distinct_names": len(counts),
        "raw_samples": output[:250],
        "clean_rows": len(clean) - 1,
        "clean_unique_names": len(set(nonempty_names)),
        "clean_suffix_violations": suffix_violations[:20],
        "clean_sorted_by_opd": sorted_ok,
        "clean_first_15_names": nonempty_names[:15],
    }, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
