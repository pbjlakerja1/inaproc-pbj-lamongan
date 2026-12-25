"""Build Looker Studio-ready tables from the latest INAPROC realization snapshot."""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
import re
from typing import Any

from gspread import Spreadsheet
from gspread.exceptions import WorksheetNotFound
from gspread.utils import rowcol_to_a1

from src.sheets_uploader import (
    _sheet_value,
    format_display_header,
    parse_indonesian_number,
)
from src.validator import EXPECTED_COLUMNS

CLEAN_EXTRA_COLUMNS = (
    "persentase_realisasi",
    "sisa_pagu",
    "status_kode_rup",
)

OPD_HEADERS = (
    "nama_satuan_kerja",
    "jumlah_paket",
    "total_nilai_pagu",
    "total_nilai_realisasi",
    "total_nilai_pdn",
    "total_nilai_umk",
    "persentase_realisasi",
    "paket_tanpa_kode_rup",
)

JENIS_HEADERS = (
    "jenis_pengadaan",
    "jumlah_paket",
    "total_nilai_pagu",
    "total_nilai_realisasi",
    "total_nilai_pdn",
    "total_nilai_umk",
    "persentase_realisasi",
)


def normalize_satker_name(value: object) -> str:
    """Remove INAPROC's trailing satker code (or empty code marker) from a name."""
    name = " ".join(str(value or "").split())
    # Examples: "DINAS ... - 1.03.0.00.0.00.05.0000",
    # "BAGIAN PBJ - 324639", and "PUSKESMAS ... -".
    name = re.sub(r"\s+-\s*(?:[0-9][0-9.]*)?$", "", name)
    return name.strip()


def _normalized_records(records: list[dict[str, str]]) -> list[dict[str, str]]:
    """Copy records and standardize the satker label only in derived tables."""
    normalized: list[dict[str, str]] = []
    for record in records:
        item = dict(record)
        item["nama_satuan_kerja"] = normalize_satker_name(
            record.get("nama_satuan_kerja", "")
        )
        normalized.append(item)
    return normalized


def _decimal(value: object) -> Decimal:
    parsed = parse_indonesian_number(value)
    return Decimal(str(parsed or 0))


def _worksheet(spreadsheet: Spreadsheet, title: str, cols: int):
    try:
        sheet = spreadsheet.worksheet(title)
    except WorksheetNotFound:
        sheet = spreadsheet.add_worksheet(title=title, rows=1000, cols=max(cols, 26))
    return sheet


def _replace_table(spreadsheet: Spreadsheet, title: str, rows: list[list[Any]]) -> int:
    if not rows:
        raise ValueError(f"Tabel {title} tidak memiliki header.")
    width = len(rows[0])
    if any(len(row) != width for row in rows):
        raise ValueError(f"Jumlah kolom pada tabel {title} tidak konsisten.")

    sheet = _worksheet(spreadsheet, title, width)
    previous = sheet.get_all_values()
    write_rows = max(len(rows), len(previous), 1)
    payload = rows + [[""] * width for _ in range(write_rows - len(rows))]
    sheet.resize(
        rows=max(sheet.row_count, write_rows),
        cols=max(sheet.col_count, width),
    )
    last_col = rowcol_to_a1(1, width).rstrip("1")
    sheet.update(
        values=payload,
        range_name=f"A1:{last_col}{write_rows}",
        value_input_option="RAW",
    )
    return len(rows) - 1


def _build_clean_table(records: list[dict[str, str]]) -> list[list[Any]]:
    headers = list(EXPECTED_COLUMNS) + list(CLEAN_EXTRA_COLUMNS)
    table: list[list[Any]] = [[format_display_header(value) for value in headers]]

    ordered_records = sorted(
        _normalized_records(records),
        key=lambda record: (
            record.get("nama_satuan_kerja", "").casefold(),
            record.get("nama_paket", "").casefold(),
            record.get("kode_paket", "").casefold(),
        ),
    )
    for record in ordered_records:
        base = [_sheet_value(column, record.get(column, "")) for column in EXPECTED_COLUMNS]
        pagu = _decimal(record.get("nilai_pagu", ""))
        realisasi = _decimal(record.get("total_nilai", ""))
        percentage = float(realisasi / pagu) if pagu > 0 else ""
        remaining = float(pagu - realisasi) if record.get("nilai_pagu", "").strip() else ""
        rup_status = "Kode RUP Kosong" if not record.get("kode_rup", "").strip() else "Ada Kode RUP"
        table.append(base + [percentage, remaining, rup_status])
    return table


def _aggregate(
    records: list[dict[str, str]],
    dimension: str,
) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for record in records:
        name = record.get(dimension, "").strip() or "(Tidak Diisi)"
        if name not in groups:
            groups[name] = {
                "name": name,
                "jumlah_paket": 0,
                "pagu": Decimal("0"),
                "realisasi": Decimal("0"),
                "pdn": Decimal("0"),
                "umk": Decimal("0"),
                "paket_tanpa_kode_rup": 0,
            }
        item = groups[name]
        item["jumlah_paket"] += 1
        item["pagu"] += _decimal(record.get("nilai_pagu", ""))
        item["realisasi"] += _decimal(record.get("total_nilai", ""))
        item["pdn"] += _decimal(record.get("nilai_pdn", ""))
        item["umk"] += _decimal(record.get("nilai_umk", ""))
        if not record.get("kode_rup", "").strip():
            item["paket_tanpa_kode_rup"] += 1
    return [groups[key] for key in sorted(groups, key=str.casefold)]


def _number(value: Decimal) -> int | float:
    return int(value) if value == value.to_integral_value() else float(value)


def _build_opd_table(records: list[dict[str, str]]) -> list[list[Any]]:
    table = [[format_display_header(value) for value in OPD_HEADERS]]
    for item in _aggregate(_normalized_records(records), "nama_satuan_kerja"):
        pagu = item["pagu"]
        realisasi = item["realisasi"]
        table.append([
            item["name"],
            item["jumlah_paket"],
            _number(pagu),
            _number(realisasi),
            _number(item["pdn"]),
            _number(item["umk"]),
            float(realisasi / pagu) if pagu > 0 else "",
            item["paket_tanpa_kode_rup"],
        ])
    return table


def _build_jenis_table(records: list[dict[str, str]]) -> list[list[Any]]:
    table = [[format_display_header(value) for value in JENIS_HEADERS]]
    for item in _aggregate(records, "jenis_pengadaan"):
        pagu = item["pagu"]
        realisasi = item["realisasi"]
        table.append([
            item["name"],
            item["jumlah_paket"],
            _number(pagu),
            _number(realisasi),
            _number(item["pdn"]),
            _number(item["umk"]),
            float(realisasi / pagu) if pagu > 0 else "",
        ])
    return table


def build_analytics_worksheets(
    spreadsheet: Spreadsheet,
    records: list[dict[str, str]],
) -> dict[str, Any]:
    """Refresh only derived tabs; preserve both RAW tabs and unrelated sheets."""
    if not records:
        raise ValueError("Data realisasi kosong; tabel analitik tidak diperbarui.")

    tables = {
        "CLEAN_REALISASI": _build_clean_table(records),
        "REKAP_OPD": _build_opd_table(records),
        "REKAP_JENIS": _build_jenis_table(records),
        "MASTER_OPD": [
            ["Nama Satuan Kerja"],
            *[[name] for name in sorted(
                {normalize_satker_name(record.get("nama_satuan_kerja", "")) for record in records
                 if normalize_satker_name(record.get("nama_satuan_kerja", ""))},
                key=str.casefold,
            )],
        ],
    }
    report: dict[str, Any] = {"status": "success", "tables": {}}
    for title, rows in tables.items():
        report["tables"][title] = {
            "rows_written": _replace_table(spreadsheet, title, rows),
            "columns": len(rows[0]),
        }

    report["built_by_separate_pipeline"] = {
        "CLEAN_RUP": "Dibangun setelah RAW_RUP diperbarui oleh pipeline RUP.",
        "REKAP_RUP_REALISASI": "Dibangun melalui pencocokan kode RUP pada pipeline RUP.",
    }
    report["not_built"] = {
        "REKAP_BULAN": "CSV realisasi saat ini tidak menyediakan tanggal transaksi.",
    }
    return report
