"""RUP CSV validation, Google Sheets publishing, and RUP-vs-realization matching."""
from __future__ import annotations

import csv
import json
import os
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

import gspread
from gspread.exceptions import WorksheetNotFound
from google.oauth2.service_account import Credentials

from src.analytics_builder import _replace_table, normalize_satker_name
from src.sheets_uploader import (
    _is_blank_row,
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
MATCH_HEADERS = (
    "kode_rup",
    "nama_satuan_kerja",
    "nama_paket_rup",
    "nama_paket_realisasi",
    "cara_pengadaan",
    "metode_pengadaan",
    "jenis_pengadaan",
    "jumlah_paket_rup",
    "nilai_rup",
    "jumlah_paket_realisasi",
    "nilai_realisasi",
    "selisih_nilai_rup_dan_realisasi",
    "persentase_realisasi_terhadap_rup",
    "kode_paket_realisasi",
    "status_pencocokan",
)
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


def _sheet_records(worksheet) -> list[dict[str, str]]:
    values = worksheet.get_all_values()
    if not values or _is_blank_row(values[0]):
        return []
    headers = values[0]
    records: list[dict[str, str]] = []
    for row in values[1:]:
        if _is_blank_row(row):
            continue
        padded = row + [""] * (len(headers) - len(row))
        records.append({header: str(padded[i] or "").strip() for i, header in enumerate(headers)})
    return records


def _number(value: Decimal) -> int | float:
    return int(value) if value == value.to_integral_value() else float(value)


def _build_rup_realisasi_match(
    rup_records: list[dict[str, str]],
    realisasi_records: list[dict[str, str]],
) -> list[list[Any]]:
    rup_groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    real_groups: dict[str, list[dict[str, str]]] = defaultdict(list)

    for record in rup_records:
        code = record.get("kode_rup", "").strip()
        if code:
            rup_groups[code].append(record)

    for index, record in enumerate(realisasi_records):
        code = record.get("kode_rup", "").strip()
        key = code if code else f"__NO_RUP__{record.get('kode_paket', '') or index}"
        real_groups[key].append(record)

    keys = set(rup_groups) | set(real_groups)
    rows: list[list[Any]] = [[format_display_header(h) for h in MATCH_HEADERS]]
    for key in sorted(keys, key=str.casefold):
        rups = rup_groups.get(key, [])
        reals = real_groups.get(key, [])
        code = key if not key.startswith("__NO_RUP__") else ""
        rup_value = sum((_money(r.get("total_nilai", "")) for r in rups), Decimal("0"))
        real_value = sum((_money(r.get("total_nilai", "")) for r in reals), Decimal("0"))
        satker_names = sorted({
            normalize_satker_name(r.get("nama_satuan_kerja", ""))
            for r in (rups or reals)
            if normalize_satker_name(r.get("nama_satuan_kerja", ""))
        }, key=str.casefold)
        rup_names = sorted({r.get("nama_paket", "").strip() for r in rups if r.get("nama_paket", "").strip()}, key=str.casefold)
        real_names = sorted({r.get("nama_paket", "").strip() for r in reals if r.get("nama_paket", "").strip()}, key=str.casefold)
        cara = sorted({r.get("cara_pengadaan", "").strip() for r in rups if r.get("cara_pengadaan", "").strip()}, key=str.casefold)
        metode = sorted({r.get("metode_pengadaan", "").strip() for r in rups if r.get("metode_pengadaan", "").strip()}, key=str.casefold)
        jenis = sorted({r.get("jenis_pengadaan", "").strip() for r in (rups or reals) if r.get("jenis_pengadaan", "").strip()}, key=str.casefold)
        package_codes = sorted({r.get("kode_paket", "").strip() for r in reals if r.get("kode_paket", "").strip()})
        if rups and reals:
            status = "Ada RUP dan Realisasi"
        elif rups:
            status = "Hanya RUP"
        elif code:
            status = "Hanya Realisasi"
        else:
            status = "Realisasi Tanpa Kode RUP"
        rows.append([
            code,
            satker_names[0] if satker_names else "",
            " | ".join(rup_names),
            " | ".join(real_names),
            " | ".join(cara),
            " | ".join(metode),
            " | ".join(jenis),
            len(rups),
            _number(rup_value),
            len(reals),
            _number(real_value),
            _number(rup_value - real_value),
            float(real_value / rup_value) if rup_value > 0 else "",
            " | ".join(package_codes),
            status,
        ])
    rows[1:] = sorted(rows[1:], key=lambda r: (str(r[1]).casefold(), str(r[0]).casefold(), str(r[2]).casefold()))
    return rows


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
    raw_realisasi = _sheet_records(spreadsheet.worksheet("RAW_REALISASI"))
    clean_rows = _build_clean_rup_table(rup_records)
    match_rows = _build_rup_realisasi_match(rup_records, raw_realisasi)
    clean_written = _replace_table(spreadsheet, "CLEAN_RUP", clean_rows)
    match_written = _replace_table(spreadsheet, "REKAP_RUP_REALISASI", match_rows)

    # Read back the published ranges so a successful API write is also verified.
    readback = {
        "RAW_RUP": sum(
            1 for row in spreadsheet.worksheet("RAW_RUP").get_all_values()[1:]
            if not _is_blank_row(row)
        ),
        "CLEAN_RUP": sum(
            1 for row in spreadsheet.worksheet("CLEAN_RUP").get_all_values()[1:]
            if not _is_blank_row(row)
        ),
        "REKAP_RUP_REALISASI": sum(
            1 for row in spreadsheet.worksheet("REKAP_RUP_REALISASI").get_all_values()[1:]
            if not _is_blank_row(row)
        ),
    }
    expected_readback = {
        "RAW_RUP": rows_uploaded,
        "CLEAN_RUP": clean_written,
        "REKAP_RUP_REALISASI": match_written,
    }
    if readback != expected_readback:
        raise RupValidationError(
            f"Jumlah baris hasil baca ulang Google Sheets tidak sesuai: "
            f"expected={expected_readback!r}, actual={readback!r}."
        )

    headers = format_non_raw_worksheet_headers(spreadsheet)
    return {
        "status": "uploaded",
        "raw_sheet": "RAW_RUP",
        "rows_uploaded": rows_uploaded,
        "clean_rup_rows": clean_written,
        "rup_realisasi_rows": match_written,
        "readback_verified": readback,
        "summary": summary,
        "header_formatting": headers,
    }
