"""Google Sheets publishing helpers for the daily INAPROC CSV pipeline."""
from __future__ import annotations

import csv
import json
import os
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

import gspread
from gspread.exceptions import WorksheetNotFound
from gspread.utils import rowcol_to_a1
from google.oauth2.service_account import Credentials

from src.validator import EXPECTED_COLUMNS

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
CURRENT_SHEET_DEFAULT = "Realisasi_Terkini"
LOG_SHEET_DEFAULT = "Log_Update"
MONEY_COLUMNS = {"nilai_pagu", "total_nilai", "nilai_pdn", "nilai_umk"}

# These schemas cover RAW, CLEAN, REKAP, LOG, and Looker Studio data marts.
MONEY_FIELDS = {
    "nilai_pagu",
    "total_nilai",
    "nilai_pdn",
    "nilai_umk",
    "sisa_pagu",
    "total_nilai_pagu",
    "total_nilai_realisasi",
    "total_nilai_rup",
    "sisa_nilai_rup",
    "nilai_realisasi_dikecualikan",
    "selisih_dari_baseline",
}
PERCENTAGE_FIELDS = {"persentase_realisasi"}
DATE_FIELDS = {"tanggal_snapshot", "tanggal_data"}
DATETIME_FIELDS = {"waktu_update_wib", "waktu_update"}
INTEGER_FIELDS = {
    "tahun_anggaran",
    "jumlah_baris",
    "kode_paket_unik",
    "duplikat_kode_paket",
    "kode_rup_kosong",
    "jumlah_paket",
    "jumlah_paket_rup",
    "jumlah_paket_realisasi",
    "jumlah_paket_dikecualikan",
    "paket_tanpa_kode_rup",
}
TEXT_IDENTIFIER_FIELDS = {"kode_paket", "kode_rup"}
SHEETS_EPOCH = datetime(1899, 12, 30)
LOG_COLUMNS = [
    "tanggal_snapshot",
    "waktu_update_wib",
    "nama_file",
    "status_validasi",
    "jumlah_baris",
    "kode_paket_unik",
    "duplikat_kode_paket",
    "kode_rup_kosong",
    "total_nilai_pagu",
    "total_nilai_realisasi",
    "total_nilai_pdn",
    "total_nilai_umk",
    "selisih_dari_baseline",
]

# Keep common Indonesian public-sector and technical abbreviations uppercase.
HEADER_ACRONYMS = {
    "api": "API",
    "csv": "CSV",
    "id": "ID",
    "opd": "OPD",
    "pbj": "PBJ",
    "pdn": "PDN",
    "rup": "RUP",
    "spse": "SPSE",
    "ti": "TI",
    "umk": "UMK",
    "url": "URL",
    "wib": "WIB",
}


class GoogleSheetsUploadError(RuntimeError):
    """Raised when the validated CSV cannot be published to Google Sheets."""


def format_display_header(value: object) -> str:
    """Convert snake_case headers to readable Title Case, preserving acronyms."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    words = [word for word in re.split(r"[_\s]+", raw) if word]
    return " ".join(
        HEADER_ACRONYMS.get(word.casefold(), word[:1].upper() + word[1:].lower())
        for word in words
    )


def format_non_raw_worksheet_headers(
    spreadsheet: gspread.Spreadsheet,
) -> dict[str, object]:
    """Format row 1 on every non-RAW tab without touching data or formulas."""
    changed: list[dict[str, object]] = []
    skipped: list[dict[str, str]] = []

    for worksheet in spreadsheet.worksheets():
        if worksheet.title.upper().startswith("RAW"):
            skipped.append({"tab": worksheet.title, "reason": "RAW tab"})
            continue

        headers = worksheet.row_values(1)
        if not headers or not any(str(value).strip() for value in headers):
            skipped.append({"tab": worksheet.title, "reason": "header row is empty"})
            continue

        # Never overwrite a formula in row 1, even if it looks like a header.
        formula_row = worksheet.get("1:1", value_render_option="FORMULA")
        formulas = [
            str(value).startswith("=")
            for row in formula_row
            for value in row
        ]
        if any(formulas):
            skipped.append({"tab": worksheet.title, "reason": "formula found in header row"})
            continue

        formatted = [format_display_header(value) for value in headers]
        nonempty = [value.casefold() for value in formatted if value]
        if len(nonempty) != len(set(nonempty)):
            skipped.append(
                {"tab": worksheet.title, "reason": "formatting would create duplicate headers"}
            )
            continue

        if formatted == headers:
            skipped.append({"tab": worksheet.title, "reason": "already formatted"})
            continue

        last_column = rowcol_to_a1(1, len(formatted)).rstrip("1")
        worksheet.update(
            values=[formatted],
            range_name=f"A1:{last_column}1",
            value_input_option="RAW",
        )
        changed.append(
            {
                "tab": worksheet.title,
                "headers_changed": sum(
                    1 for old, new in zip(headers, formatted) if old != new
                ),
            }
        )

    return {
        "tabs_changed": len(changed),
        "changed": changed,
        "tabs_skipped": skipped,
    }


def _normalize_sheet_header(value: object) -> str:
    """Normalize snake_case and display headers to one comparable key."""
    raw = str(value or "").strip().casefold()
    return re.sub(r"[^a-z0-9]+", "_", raw).strip("_")


def date_to_sheet_serial(value: date) -> int:
    """Convert a Python date to a Google Sheets serial date number."""
    return (datetime(value.year, value.month, value.day) - SHEETS_EPOCH).days


def datetime_to_sheet_serial(value: datetime) -> float:
    """Convert a local/naive datetime to a Google Sheets serial date-time number."""
    local_value = value.replace(tzinfo=None)
    return (local_value - SHEETS_EPOCH).total_seconds() / 86400


def _column_number_format(header: object) -> dict[str, str] | None:
    """Return a Google Sheets number format based on a worksheet header."""
    key = _normalize_sheet_header(header)
    if key in MONEY_FIELDS:
        return {"type": "CURRENCY", "pattern": '"Rp" #,##0;-"Rp" #,##0'}
    if key in PERCENTAGE_FIELDS:
        return {"type": "PERCENT", "pattern": "0.00%"}
    if key in DATE_FIELDS:
        return {"type": "DATE", "pattern": "dd mmm yyyy"}
    if key in DATETIME_FIELDS:
        return {"type": "DATE_TIME", "pattern": "dd mmm yyyy hh:mm:ss"}
    if key in INTEGER_FIELDS:
        return {"type": "NUMBER", "pattern": "#,##0"}
    if key in TEXT_IDENTIFIER_FIELDS:
        return {"type": "TEXT", "pattern": "@"}
    return None


def apply_worksheet_column_formats(spreadsheet: gspread.Spreadsheet) -> dict[str, object]:
    """Apply type-specific number formats to entire data columns in every worksheet.

    The format is applied from row 2 through the entire column, so newly appended
    rows inherit the same format. Only numberFormat is changed; existing fonts,
    fills, borders, alignment, widths, and header styling are preserved.
    """
    requests: list[dict[str, object]] = []
    formatted_columns: list[dict[str, object]] = []

    for worksheet in spreadsheet.worksheets():
        headers = worksheet.row_values(1)
        if not headers:
            continue

        for column_index, header in enumerate(headers):
            number_format = _column_number_format(header)
            if number_format is None:
                continue
            requests.append({
                "repeatCell": {
                    "range": {
                        "sheetId": worksheet.id,
                        "startRowIndex": 1,
                        "startColumnIndex": column_index,
                        "endColumnIndex": column_index + 1,
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "numberFormat": number_format,
                        }
                    },
                    "fields": "userEnteredFormat.numberFormat",
                }
            })
            formatted_columns.append({
                "tab": worksheet.title,
                "column": column_index + 1,
                "header": str(header),
                "type": number_format["type"],
            })

    if requests:
        spreadsheet.batch_update({"requests": requests})

    return {
        "columns_formatted": len(formatted_columns),
        "tabs_affected": len({item["tab"] for item in formatted_columns}),
        "formatted": formatted_columns,
        "applies_to_future_rows": True,
    }


def parse_indonesian_number(value: object) -> int | float | None:
    """Parse plain or Indonesian/English-formatted numeric values safely."""
    raw = str(value or "").strip()
    if not raw or raw in {"-", "—", "–"}:
        return None

    raw = raw.replace("Rp", "").replace("rp", "").replace("IDR", "")
    raw = raw.replace("\u00a0", "").replace(" ", "")
    raw = re.sub(r"[^0-9,\.\-+]", "", raw)
    if not raw or raw in {"-", "+", ".", ","}:
        return None

    if "," in raw and "." in raw:
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "," in raw:
        tail = raw.rsplit(",", 1)[-1]
        if len(tail) in {1, 2}:
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "." in raw:
        pieces = raw.split(".")
        if len(pieces) > 2 or len(pieces[-1]) == 3:
            raw = raw.replace(".", "")

    try:
        number = Decimal(raw)
    except InvalidOperation as exc:
        raise GoogleSheetsUploadError(
            f"Nilai numerik tidak dapat dibaca: {value!r}"
        ) from exc

    if not number.is_finite():
        raise GoogleSheetsUploadError(f"Nilai numerik tidak valid: {value!r}")
    if number == number.to_integral_value():
        return int(number)
    return float(number)


def _sheet_value(column: str, raw_value: str) -> object:
    if column in MONEY_COLUMNS or column == "tahun_anggaran":
        return parse_indonesian_number(raw_value)
    return raw_value or ""


def read_csv_for_sheets(csv_path: Path) -> tuple[list[list[object]], list[dict[str, str]]]:
    """Read the export without dropping rows and prepare typed sheet values."""
    csv_path = Path(csv_path)
    if not csv_path.is_file() or csv_path.stat().st_size == 0:
        raise GoogleSheetsUploadError(f"CSV tidak ditemukan atau kosong: {csv_path}")

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or []) != EXPECTED_COLUMNS:
            raise GoogleSheetsUploadError(
                "Header CSV berubah setelah validasi; Google Sheets tidak diperbarui."
            )

        records: list[dict[str, str]] = []
        values: list[list[object]] = [list(EXPECTED_COLUMNS)]
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise GoogleSheetsUploadError(
                    "Ada baris CSV dengan jumlah field tidak sesuai; "
                    "Google Sheets tidak diperbarui."
                )
            clean_row = {
                column: str(row.get(column, "") or "")
                for column in EXPECTED_COLUMNS
            }
            records.append(clean_row)
            values.append(
                [_sheet_value(column, clean_row[column]) for column in EXPECTED_COLUMNS]
            )

    if not records:
        raise GoogleSheetsUploadError(
            "CSV tidak memiliki baris data; Google Sheets tidak diperbarui."
        )
    return values, records


def _is_blank_row(row: list[object] | tuple[object, ...]) -> bool:
    """Return True when a worksheet row has no non-whitespace values."""
    return not any(str(value).strip() for value in row)


def _sum_money(records: list[dict[str, str]], column: str) -> int | float:
    total = Decimal("0")
    for record in records:
        parsed = parse_indonesian_number(record.get(column, ""))
        if parsed is not None:
            total += Decimal(str(parsed))
    if total == total.to_integral_value():
        return int(total)
    return float(total)


def _get_or_create_worksheet(
    spreadsheet: gspread.Spreadsheet,
    title: str,
    *,
    rows: int = 1000,
    cols: int = 26,
) -> gspread.Worksheet:
    try:
        return spreadsheet.worksheet(title)
    except WorksheetNotFound:
        return spreadsheet.add_worksheet(title=title, rows=rows, cols=cols)


def _publish_current_data(
    spreadsheet: gspread.Spreadsheet,
    values: list[list[object]],
    *,
    title: str,
) -> int:
    """Replace the current data in one values-update request, preserving its tab ID.

    Old rows below a shorter new export are included as blank values in the
    same request. There is deliberately no clear-then-write gap.
    """
    column_count = len(EXPECTED_COLUMNS)
    worksheet = _get_or_create_worksheet(
        spreadsheet,
        title,
        rows=max(1000, len(values)),
        cols=max(26, column_count),
    )

    existing_header = worksheet.row_values(1)
    if existing_header and existing_header != list(EXPECTED_COLUMNS):
        raise GoogleSheetsUploadError(
            f"Header tab {title!r} tidak sesuai dengan 19 kolom INAPROC. "
            "Tab tersebut tidak ditimpa."
        )

    target_rows = max(worksheet.row_count, len(values))
    if worksheet.row_count < target_rows or worksheet.col_count < column_count:
        worksheet.resize(
            rows=target_rows,
            cols=max(worksheet.col_count, column_count),
        )

    payload = [list(row) for row in values]
    blank_row = [""] * column_count
    payload.extend([blank_row.copy() for _ in range(target_rows - len(payload))])

    try:
        worksheet.update(
            values=payload,
            range_name=f"A1:S{target_rows}",
            value_input_option="RAW",
        )
    except Exception as exc:
        raise GoogleSheetsUploadError(
            "Pembaruan tab data terkini gagal. Tidak ada langkah clear terpisah "
            "yang mengosongkan data lama; periksa log API lalu jalankan ulang."
        ) from exc

    return len(values) - 1


def _upsert_daily_log(
    spreadsheet: gspread.Spreadsheet,
    records: list[dict[str, str]],
    *,
    csv_path: Path,
    log_title: str,
    validation_summary: dict[str, object],
) -> None:
    worksheet = _get_or_create_worksheet(
        spreadsheet,
        log_title,
        rows=1000,
        cols=len(LOG_COLUMNS),
    )
    existing = worksheet.get_all_values(value_render_option="UNFORMATTED_VALUE")
    display_log_columns = [format_display_header(column) for column in LOG_COLUMNS]

    if not existing or _is_blank_row(existing[0]):
        worksheet.update(
            values=[display_log_columns],
            range_name="A1:M1",
            value_input_option="RAW",
        )
        existing = [display_log_columns]
    elif existing[0] not in (LOG_COLUMNS, display_log_columns):
        raise GoogleSheetsUploadError(
            f"Header tab {log_title!r} tidak sesuai. "
            "Tab log tidak diubah agar struktur yang sudah ada tidak rusak."
        )
    elif existing[0] == LOG_COLUMNS:
        worksheet.update(
            values=[display_log_columns],
            range_name="A1:M1",
            value_input_option="RAW",
        )
        existing[0] = display_log_columns

    now = datetime.now(ZoneInfo("Asia/Jakarta"))
    now_date_serial = date_to_sheet_serial(now.date())
    now_datetime_serial = datetime_to_sheet_serial(now)
    unique_packages = len(
        {
            record.get("kode_paket", "").strip()
            for record in records
            if record.get("kode_paket", "").strip()
        }
    )
    empty_rup = sum(
        1 for record in records if not record.get("kode_rup", "").strip()
    )
    duplicate_count = max(0, len(records) - unique_packages)

    log_row: list[object] = [
        now_date_serial,
        now_datetime_serial,
        Path(csv_path).name,
        "valid",
        len(records),
        unique_packages,
        duplicate_count,
        empty_rup,
        _sum_money(records, "nilai_pagu"),
        _sum_money(records, "total_nilai"),
        _sum_money(records, "nilai_pdn"),
        _sum_money(records, "nilai_umk"),
        validation_summary.get("selisih_dari_baseline", ""),
    ]

    existing_date_rows = []
    for index, row in enumerate(existing[1:]):
        if not row:
            continue
        value = row[0]
        try:
            matches_today = float(value) == float(now_date_serial)
        except (TypeError, ValueError):
            matches_today = str(value).strip() == now.date().isoformat()
        if matches_today:
            existing_date_rows.append(index + 2)
    if existing_date_rows:
        row_number = existing_date_rows[-1]
        worksheet.update(
            values=[log_row],
            range_name=f"A{row_number}:M{row_number}",
            value_input_option="RAW",
        )
    else:
        worksheet.append_row(log_row, value_input_option="RAW")


def publish_csv_to_google_sheets(
    csv_path: Path,
    *,
    validation_summary: dict[str, object],
) -> dict[str, object]:
    """Publish a validated CSV and standardize all non-RAW worksheet headers."""
    service_account_json = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    spreadsheet_id = os.getenv("GOOGLE_SPREADSHEET_ID", "").strip()
    if not service_account_json or not spreadsheet_id:
        raise GoogleSheetsUploadError(
            "Konfigurasi Google Sheets belum lengkap. Isi secret "
            "GOOGLE_SERVICE_ACCOUNT_JSON dan variable GOOGLE_SPREADSHEET_ID."
        )

    current_title = os.getenv("GOOGLE_CURRENT_SHEET", CURRENT_SHEET_DEFAULT).strip()
    log_title = os.getenv("GOOGLE_LOG_SHEET", LOG_SHEET_DEFAULT).strip()
    if not current_title or not log_title or current_title == log_title:
        raise GoogleSheetsUploadError("Nama tab Google Sheets tidak valid.")

    try:
        service_account_info = json.loads(service_account_json)
        credentials = Credentials.from_service_account_info(
            service_account_info,
            scopes=SCOPES,
        )
        client = gspread.authorize(credentials)
        spreadsheet = client.open_by_key(spreadsheet_id)
    except Exception as exc:
        raise GoogleSheetsUploadError(
            "Autentikasi atau akses spreadsheet gagal. Periksa JSON service account, "
            "Spreadsheet ID, dan pastikan spreadsheet dibagikan kepada email service account."
        ) from exc

    values, records = read_csv_for_sheets(csv_path)

    rows_written = _publish_current_data(
        spreadsheet,
        values,
        title=current_title,
    )
    _upsert_daily_log(
        spreadsheet,
        records,
        csv_path=Path(csv_path),
        log_title=log_title,
        validation_summary=validation_summary,
    )
    header_formatting = format_non_raw_worksheet_headers(spreadsheet)
    from src.analytics_builder import build_analytics_worksheets

    analytics = build_analytics_worksheets(spreadsheet, records)
    column_formatting = apply_worksheet_column_formats(spreadsheet)

    return {
        "status": "uploaded",
        "spreadsheet_id": spreadsheet_id,
        "current_sheet": current_title,
        "log_sheet": log_title,
        "rows_uploaded": rows_written,
        "daily_log": "upserted",
        "header_formatting": header_formatting,
        "analytics": analytics,
        "column_formatting": column_formatting,
    }
