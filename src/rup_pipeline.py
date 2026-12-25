"""RUP CSV validation and Google Sheets publishing."""
from __future__ import annotations

import csv
import json
import os
from decimal import Decimal
from pathlib import Path
from typing import Any

import gspread
from gspread.exceptions import WorksheetNotFound
from google.oauth2.service_account import Credentials

from src.analytics_builder import _replace_table, normalize_satker_name
from src.sheets_uploader import (
    _is_blank_row,
    apply_worksheet_column_formats,
    format_display_header,
    format_non_raw_worksheet_headers,
    parse_indonesian_number,
)

RUP_COLUMNS = (
    "nama_instansi",
    "nama_satuan_kerja",
    "tahun_anggaran",
    "cara_pengadaan",
    "metode_pengadaan",
    "jenis_pengadaan",
    "nama_paket",
    "kode_rup",
    "sumber_dana",
    "produk_dalam_negeri",
    "status_umk",
    "is_multiyears_agg",
    "total_nilai",
)
RUP_EXTRA_COLUMNS = ("status_kode_rup",)
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


class RupValidationError(ValueError):
    """Raised when an INAPROC RUP CSV is structurally or semantically invalid."""


def _money(value: object) -> Decimal:
    parsed = parse_indonesian_number(value)
    return Decimal(str(parsed or 0))


def _sheet_value(column: str, value: str) -> object:
    if column in {"tahun_anggaran", "total_nilai"}:
        return parse_indonesian_number(value)
    return value or ""


def read_and_validate_rup_csv(
    csv_path: Path,
    *,
    expected_year: int,
    expected_agency: str,
) -> tuple[list[list[object]], list[dict[str, str]], dict[str, Any]]:
    csv_path = Path(csv_path)
    if not csv_path.is_file() or csv_path.stat().st_size == 0:
        raise RupValidationError(f"CSV RUP tidak ditemukan atau kosong: {csv_path}")

    records: list[dict[str, str]] = []
    values: list[list[object]] = [list(RUP_COLUMNS)]
    years: set[str] = set()
    agencies: set[str] = set()
    empty_codes = 0
    codes: list[str] = []

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != RUP_COLUMNS:
            raise RupValidationError(
                "Header CSV RUP berubah. "
                f"Kolom yang diharapkan={list(RUP_COLUMNS)!r}; "
                f"kolom aktual={reader.fieldnames!r}."
            )
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise RupValidationError(
                    "CSV RUP memiliki baris dengan jumlah field yang tidak sesuai."
                )
            record = {column: str(row.get(column, "") or "").strip() for column in RUP_COLUMNS}
            records.append(record)
            years.add(record["tahun_anggaran"])
            agencies.add(record["nama_instansi"].strip().upper())
            code = record["kode_rup"].strip()
            if code:
                codes.append(code)
            else:
                empty_codes += 1
            values.append([_sheet_value(column, record[column]) for column in RUP_COLUMNS])

    if not records:
        raise RupValidationError("CSV RUP tidak memiliki baris data.")
    if years != {str(expected_year)}:
        raise RupValidationError(
            f"Tahun anggaran CSV RUP tidak sesuai: {sorted(years)!r}."
        )
    if agencies != {expected_agency.strip().upper()}:
        raise RupValidationError(
            f"Instansi CSV RUP tidak sesuai: {sorted(agencies)!r}."
        )

    unique_codes = len(set(codes))
    summary = {
        "status": "valid",
        "rows": len(records),
        "columns": len(RUP_COLUMNS),
        "tahun_anggaran": sorted(years),
        "nama_instansi": sorted(agencies),
        "kode_rup_terisi": len(codes),
        "kode_rup_unik": unique_codes,
        "duplikat_kode_rup": len(codes) - unique_codes,
        "kode_rup_kosong": empty_codes,
        "total_nilai_rup": sum((_money(r["total_nilai"]) for r in records), Decimal("0")),
    }
    summary["total_nilai_rup"] = int(summary["total_nilai_rup"]) if summary["total_nilai_rup"] == summary["total_nilai_rup"].to_integral_value() else float(summary["total_nilai_rup"])
    return values, records, summary


def _build_clean_rup_table(records: list[dict[str, str]]) -> list[list[Any]]:
    headers = list(RUP_COLUMNS) + list(RUP_EXTRA_COLUMNS)
    table: list[list[Any]] = [[format_display_header(h) for h in headers]]
    ordered = sorted(
        records,
        key=lambda r: (
            normalize_satker_name(r.get("nama_satuan_kerja", "")).casefold(),
            r.get("nama_paket", "").casefold(),
            r.get("kode_rup", "").casefold(),
        ),
    )
    for record in ordered:
        row = []
        for column in RUP_COLUMNS:
            value = record.get(column, "")
            if column == "nama_satuan_kerja":
                value = normalize_satker_name(value)
            row.append(_sheet_value(column, value))
        row.append("Kode RUP Kosong" if not record.get("kode_rup", "").strip() else "Ada Kode RUP")
        table.append(row)
    return table


def _publish_raw_rup(spreadsheet, values: list[list[object]]) -> int:
    try:
        worksheet = spreadsheet.worksheet("RAW_RUP")
    except WorksheetNotFound:
        worksheet = spreadsheet.add_worksheet(title="RAW_RUP", rows=max(1000, len(values)), cols=len(RUP_COLUMNS))
    existing_header = worksheet.row_values(1)
    if existing_header and existing_header != list(RUP_COLUMNS):
        raise RupValidationError(
            "Header tab RAW_RUP tidak sesuai dengan 13 kolom ekspor RUP. Tab tidak ditimpa."
        )
    target_rows = max(worksheet.row_count, len(values))
    if worksheet.row_count < target_rows or worksheet.col_count < len(RUP_COLUMNS):
        worksheet.resize(rows=target_rows, cols=max(worksheet.col_count, len(RUP_COLUMNS)))
    payload = [list(row) for row in values]
    payload.extend([[""] * len(RUP_COLUMNS) for _ in range(target_rows - len(payload))])
    worksheet.update(
        values=payload,
        range_name=f"A1:M{target_rows}",
        value_input_option="RAW",
    )
    return len(values) - 1


def publish_rup_csv_to_google_sheets(
    csv_path: Path,
    *,
    expected_year: int,
    expected_agency: str,
) -> dict[str, Any]:
    values, rup_records, summary = read_and_validate_rup_csv(
        csv_path,
        expected_year=expected_year,
        expected_agency=expected_agency,
    )
    service_account_json = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    spreadsheet_id = os.getenv("GOOGLE_SPREADSHEET_ID", "").strip()
    if not service_account_json or not spreadsheet_id:
        raise RupValidationError("Konfigurasi Google Sheets untuk publikasi RUP belum lengkap.")
    try:
        credentials = Credentials.from_service_account_info(
            json.loads(service_account_json),
            scopes=SCOPES,
        )
        client = gspread.authorize(credentials)
        spreadsheet = client.open_by_key(spreadsheet_id)
    except Exception as exc:
        raise RupValidationError(
            "Autentikasi atau akses Google Sheets untuk RUP gagal."
        ) from exc

    rows_uploaded = _publish_raw_rup(spreadsheet, values)
    clean_rows = _build_clean_rup_table(rup_records)
    clean_written = _replace_table(spreadsheet, "CLEAN_RUP", clean_rows)

    # Verify both RUP tabs by reading their published rows back from Sheets.
    readback = {
        "RAW_RUP": sum(
            1 for row in spreadsheet.worksheet("RAW_RUP").get_all_values()[1:]
            if not _is_blank_row(row)
        ),
        "CLEAN_RUP": sum(
            1 for row in spreadsheet.worksheet("CLEAN_RUP").get_all_values()[1:]
            if not _is_blank_row(row)
        ),
    }
    expected_readback = {"RAW_RUP": rows_uploaded, "CLEAN_RUP": clean_written}
    if readback != expected_readback:
        raise RupValidationError(
            f"Jumlah baris hasil baca ulang Google Sheets tidak sesuai: "
            f"expected={expected_readback!r}, actual={readback!r}."
        )

    headers = format_non_raw_worksheet_headers(spreadsheet)
    from src.dashboard_builder import build_dashboard_tables

    dashboard = build_dashboard_tables(spreadsheet)
    column_formatting = apply_worksheet_column_formats(spreadsheet)
    return {
        "status": "uploaded",
        "raw_sheet": "RAW_RUP",
        "rows_uploaded": rows_uploaded,
        "clean_rup_rows": clean_written,
        "readback_verified": readback,
        "summary": summary,
        "header_formatting": headers,
        "dashboard": dashboard,
        "column_formatting": column_formatting,
    }
