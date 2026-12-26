"""Build Looker Studio data marts from the latest INAPROC RUP and realization snapshots."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from gspread import Spreadsheet

from src.analytics_builder import _replace_table, normalize_satker_name
from src.sheets_uploader import (
    date_to_sheet_serial,
    datetime_to_sheet_serial,
    format_display_header,
    parse_indonesian_number,
)

METHOD_ORDER = (
    "E-Purchasing",
    "Pengadaan Langsung",
    "Tender",
    "Penunjukan Langsung",
    "Pencatatan Non Tender",
    "Pencatatan Swakelola",
    "Seleksi",
    "Lainnya/Tidak Terklasifikasi",
)
CARA_ORDER = ("Penyedia", "Swakelola", "Tidak Terpetakan")


def _text(value: object) -> str:
    return " ".join(str(value or "").strip().split())


def _amount(value: object) -> Decimal:
    parsed = parse_indonesian_number(value)
    return Decimal(str(parsed or 0))


def _number(value: Decimal) -> int | float:
    return int(value) if value == value.to_integral_value() else float(value)


def _method(value: object) -> str:
    raw = _text(value)
    key = raw.casefold().replace("-", " ")
    key = " ".join(key.split())
    aliases = {
        "e purchasing": "E-Purchasing",
        "e-purchasing": "E-Purchasing",
        "pengadaan langsung": "Pengadaan Langsung",
        "tender": "Tender",
        "penunjukan langsung": "Penunjukan Langsung",
        "non tender": "Pencatatan Non Tender",
        "pencatatan non tender": "Pencatatan Non Tender",
        "swakelola": "Pencatatan Swakelola",
        "pencatatan swakelola": "Pencatatan Swakelola",
        "seleksi": "Seleksi",
        "dikecualikan": "Lainnya/Tidak Terklasifikasi",
        "tidak terdefinisi pada sumber data": "Lainnya/Tidak Terklasifikasi",
        "lainnya/tidak terklasifikasi": "Lainnya/Tidak Terklasifikasi",
    }
    return aliases.get(key, raw or "(Tidak Diisi)")


def _cara(value: object) -> str:
    key = _text(value).casefold()
    if key == "penyedia":
        return "Penyedia"
    if key == "swakelola":
        return "Swakelola"
    return "Tidak Terpetakan"


def _is_excluded_realization(record: dict[str, Any]) -> bool:
    # Global dashboard rule: no realization row at the "Pemilihan Selesai"
    # stage is counted, regardless of procurement method. RUP values remain
    # intact; only realization facts are filtered before every dashboard
    # aggregation (summary, OPD, cara pengadaan, and metode).
    stage = _text(record.get("tahapan_pengadaan")).casefold()
    return "pemilihan selesai" in stage


def _read_records(spreadsheet: Spreadsheet, title: str) -> list[dict[str, Any]]:
    worksheet = spreadsheet.worksheet(title)
    records = worksheet.get_all_records(default_blank="")
    return [
        {str(key): value for key, value in row.items()}
        for row in records
        if any(_text(value) for value in row.values())
    ]


def _table(headers: tuple[str, ...], rows: list[list[Any]]) -> list[list[Any]]:
    return [[format_display_header(h) for h in headers], *rows]


def _aggregate_amounts(
    records: list[dict[str, Any]],
    dimension: str,
    *,
    normalize_name: bool = False,
) -> dict[str, Decimal]:
    totals: dict[str, Decimal] = defaultdict(Decimal)
    for record in records:
        value = _text(record.get(dimension)) or "(Tidak Diisi)"
        if normalize_name:
            value = normalize_satker_name(value) or "(Tidak Diisi)"
        totals[value] += _amount(record.get("total_nilai"))
    return totals


def build_dashboard_tables(spreadsheet: Spreadsheet) -> dict[str, Any]:
    """Refresh dashboard fact tables; all totals are based on the latest snapshots."""
    rup_records = _read_records(spreadsheet, "RAW_RUP")
    realization_records = _read_records(spreadsheet, "RAW_REALISASI")
    if not rup_records:
        raise ValueError("RAW_RUP kosong; tabel dashboard tidak diperbarui.")
    if not realization_records:
        raise ValueError("RAW_REALISASI kosong; tabel dashboard tidak diperbarui.")

    included_realization = [
        row for row in realization_records if not _is_excluded_realization(row)
    ]
    excluded_realization = [
        row for row in realization_records if _is_excluded_realization(row)
    ]

    rup_total = sum((_amount(row.get("total_nilai")) for row in rup_records), Decimal("0"))
    realization_total = sum(
        (_amount(row.get("total_nilai")) for row in included_realization),
        Decimal("0"),
    )
    excluded_total = sum(
        (_amount(row.get("total_nilai")) for row in excluded_realization),
        Decimal("0"),
    )
    percentage = float(realization_total / rup_total) if rup_total > 0 else ""
    remaining = rup_total - realization_total
    now = datetime.now(ZoneInfo("Asia/Jakarta"))

    summary_headers = (
        "tanggal_data",
        "waktu_update",
        "jumlah_paket_rup",
        "total_nilai_rup",
        "jumlah_paket_realisasi",
        "total_nilai_realisasi",
        "persentase_realisasi",
        "sisa_nilai_rup",
        "jumlah_paket_dikecualikan",
        "nilai_realisasi_dikecualikan",
    )
    summary_row = [[
        date_to_sheet_serial(now.date()),
        datetime_to_sheet_serial(now),
        len(rup_records),
        _number(rup_total),
        len(included_realization),
        _number(realization_total),
        percentage,
        _number(remaining),
        len(excluded_realization),
        _number(excluded_total),
    ]]

    # OPD comparison uses the same normalized satker labels on both sources.
    rup_by_opd = _aggregate_amounts(
        rup_records, "nama_satuan_kerja", normalize_name=True
    )
    real_by_opd = _aggregate_amounts(
        included_realization, "nama_satuan_kerja", normalize_name=True
    )
    opd_headers = (
        "nama_satuan_kerja",
        "total_nilai_rup",
        "total_nilai_realisasi",
        "persentase_realisasi",
        "sisa_nilai_rup",
    )
    opd_rows: list[list[Any]] = []
    for name in sorted(set(rup_by_opd) | set(real_by_opd), key=str.casefold):
        planned = rup_by_opd.get(name, Decimal("0"))
        actual = real_by_opd.get(name, Decimal("0"))
        opd_rows.append([
            name,
            _number(planned),
            _number(actual),
            float(actual / planned) if planned > 0 else "",
            _number(planned - actual),
        ])

    # cara_pengadaan is only available in the RUP export. Map realization to it
    # through kode_rup; unmatched realization remains visible as Tidak Terpetakan.
    rup_by_code = {
        _text(row.get("kode_rup")): row
        for row in rup_records
        if _text(row.get("kode_rup"))
    }
    rup_by_cara: dict[str, Decimal] = defaultdict(Decimal)
    for row in rup_records:
        rup_by_cara[_cara(row.get("cara_pengadaan"))] += _amount(row.get("total_nilai"))
    real_by_cara: dict[str, Decimal] = defaultdict(Decimal)
    for row in included_realization:
        code = _text(row.get("kode_rup"))
        rup = rup_by_code.get(code)
        category = _cara(rup.get("cara_pengadaan")) if rup else "Tidak Terpetakan"
        real_by_cara[category] += _amount(row.get("total_nilai"))
    cara_headers = (
        "cara_pengadaan",
        "total_nilai_rup",
        "total_nilai_realisasi",
        "persentase_realisasi",
        "sisa_nilai_rup",
    )
    cara_rows = []
    for category in CARA_ORDER:
        planned = rup_by_cara.get(category, Decimal("0"))
        actual = real_by_cara.get(category, Decimal("0"))
        cara_rows.append([
            category,
            _number(planned),
            _number(actual),
            float(actual / planned) if planned > 0 else "",
            _number(planned - actual),
        ])

    # Compare planned and actual by procurement method. The actual amount uses
    # the realization method field, with a fallback to the matched RUP method.
    rup_by_method: dict[str, Decimal] = defaultdict(Decimal)
    for row in rup_records:
        rup_by_method[_method(row.get("metode_pengadaan"))] += _amount(row.get("total_nilai"))
    real_by_method: dict[str, Decimal] = defaultdict(Decimal)
    for row in included_realization:
        method_value = _text(row.get("metode_pengadaan"))
        if not method_value:
            rup = rup_by_code.get(_text(row.get("kode_rup")))
            method_value = rup.get("metode_pengadaan", "") if rup else ""
        real_by_method[_method(method_value)] += _amount(row.get("total_nilai"))

    method_headers = (
        "metode_pengadaan",
        "total_nilai_rup",
        "total_nilai_realisasi",
        "persentase_realisasi",
        "sisa_nilai_rup",
    )
    extra_methods = sorted(
        (set(rup_by_method) | set(real_by_method)) - set(METHOD_ORDER),
        key=str.casefold,
    )
    method_rows = []
    for category in (*METHOD_ORDER, *extra_methods):
        planned = rup_by_method.get(category, Decimal("0"))
        actual = real_by_method.get(category, Decimal("0"))
        method_rows.append([
            category,
            _number(planned),
            _number(actual),
            float(actual / planned) if planned > 0 else "",
            _number(planned - actual),
        ])

    tables = {
        "DASHBOARD_RINGKASAN": _table(summary_headers, summary_row),
        "DASHBOARD_OPD": _table(opd_headers, opd_rows),
        "DASHBOARD_CARA_PENGADAAN": _table(cara_headers, cara_rows),
        "DASHBOARD_METODE": _table(method_headers, method_rows),
    }
    report = {"status": "success", "tables": {}}
    for title, rows in tables.items():
        report["tables"][title] = {
            "rows_written": _replace_table(spreadsheet, title, rows),
            "columns": len(rows[0]),
        }
    report["totals"] = {
        "total_nilai_rup": _number(rup_total),
        "total_nilai_realisasi": _number(realization_total),
        "persentase_realisasi": percentage,
        "sisa_nilai_rup": _number(remaining),
    }
    report["method_categories"] = list((*METHOD_ORDER, *extra_methods))
    report["realization_filter"] = {
        "included_rows": len(included_realization),
        "excluded_rows": len(excluded_realization),
        "excluded_value": _number(excluded_total),
        "rule": (
            "Semua metode pengadaan dikecualikan dari seluruh agregasi realisasi "
            "dashboard jika tahapan_pengadaan memuat 'Pemilihan Selesai'."
        ),
    }
    return report
