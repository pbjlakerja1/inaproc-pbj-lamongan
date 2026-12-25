from __future__ import annotations

import csv

import pytest

from src.sheets_uploader import (
    GoogleSheetsUploadError,
    parse_indonesian_number,
    read_csv_for_sheets,
    _is_blank_row,
    format_display_header,
    apply_worksheet_column_formats,
    date_to_sheet_serial,
    datetime_to_sheet_serial,
)
from src.validator import EXPECTED_COLUMNS


def _row(**overrides):
    row = {column: "" for column in EXPECTED_COLUMNS}
    row.update(
        {
            "nama_instansi": "KAB. LAMONGAN",
            "nama_satuan_kerja": "DINAS CONTOH",
            "kode_paket": "00001234",
            "kode_rup": "00005678",
            "tahun_anggaran": "2026",
            "nilai_pagu": "1.234.567,89",
            "total_nilai": "500.000",
            "nilai_pdn": "0",
            "nilai_umk": "0",
        }
    )
    row.update(overrides)
    return row


def _write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=EXPECTED_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1.234.567", 1234567),
        ("1.234.567,89", 1234567.89),
        ("1,234,567.89", 1234567.89),
        ("500000", 500000),
        ("", None),
        ("-", None),
    ],
)
def test_parse_indonesian_number(raw, expected):
    assert parse_indonesian_number(raw) == expected


def test_read_csv_preserves_identifier_leading_zeroes_and_converts_amounts(tmp_path):
    path = tmp_path / "sample.csv"
    _write_csv(path, [_row()])
    values, records = read_csv_for_sheets(path)

    assert len(records) == 1
    assert values[0] == list(EXPECTED_COLUMNS)
    assert values[1][EXPECTED_COLUMNS.index("kode_paket")] == "00001234"
    assert values[1][EXPECTED_COLUMNS.index("kode_rup")] == "00005678"
    assert values[1][EXPECTED_COLUMNS.index("tahun_anggaran")] == 2026
    assert values[1][EXPECTED_COLUMNS.index("nilai_pagu")] == 1234567.89


def test_read_csv_rejects_wrong_header(tmp_path):
    path = tmp_path / "wrong.csv"
    path.write_text(
        "nama_instansi,nama_paket\nKAB. LAMONGAN,contoh\n",
        encoding="utf-8",
    )
    with pytest.raises(GoogleSheetsUploadError, match="Header CSV berubah"):
        read_csv_for_sheets(path)


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ([], True),
        (["", "", "  "], True),
        (["tanggal_snapshot", "", ""], False),
        ([0, "", None], False),
    ],
)
def test_is_blank_row(row, expected):
    assert _is_blank_row(row) is expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("nama_instansi", "Nama Instansi"),
        ("kode_rup", "Kode RUP"),
        ("total_nilai_pdn", "Total Nilai PDN"),
        ("waktu_update_wib", "Waktu Update WIB"),
        ("jumlah_baris", "Jumlah Baris"),
        ("  nama__paket  ", "Nama Paket"),
        ("", ""),
    ],
)
def test_format_display_header(raw, expected):
    assert format_display_header(raw) == expected


class _FormatWorksheet:
    def __init__(self, title, sheet_id, headers):
        self.title = title
        self.id = sheet_id
        self._headers = headers

    def row_values(self, row):
        return self._headers if row == 1 else []


class _FormatSpreadsheet:
    def __init__(self, worksheets):
        self._worksheets = worksheets
        self.batch_requests = None

    def worksheets(self):
        return self._worksheets

    def batch_update(self, body):
        self.batch_requests = body["requests"]


def test_apply_worksheet_column_formats_sets_types_by_header_and_future_rows():
    spreadsheet = _FormatSpreadsheet([
        _FormatWorksheet("RAW_REALISASI", 101, [
            "kode_paket", "tahun_anggaran", "nilai_pagu", "total_nilai",
        ]),
        _FormatWorksheet("DASHBOARD_RINGKASAN", 102, [
            "Tanggal Data", "Waktu Update", "Jumlah Paket RUP",
            "Total Nilai RUP", "Persentase Realisasi", "Sisa Nilai RUP",
        ]),
    ])

    result = apply_worksheet_column_formats(spreadsheet)
    requests = spreadsheet.batch_requests
    formats = {
        (request["repeatCell"]["range"]["sheetId"],
         request["repeatCell"]["range"]["startColumnIndex"]):
        request["repeatCell"]["cell"]["userEnteredFormat"]["numberFormat"]["type"]
        for request in requests
    }

    assert formats[(101, 0)] == "TEXT"
    assert formats[(101, 1)] == "NUMBER"
    assert formats[(101, 2)] == "CURRENCY"
    assert formats[(101, 3)] == "CURRENCY"
    assert formats[(102, 0)] == "DATE"
    assert formats[(102, 1)] == "DATE_TIME"
    assert formats[(102, 3)] == "CURRENCY"
    assert formats[(102, 4)] == "PERCENT"
    assert result["applies_to_future_rows"] is True
    assert all(
        request["repeatCell"]["fields"] == "userEnteredFormat.numberFormat"
        and request["repeatCell"]["range"]["startRowIndex"] == 1
        and "endRowIndex" not in request["repeatCell"]["range"]
        for request in requests
    )


def test_date_values_are_written_as_google_sheets_serials():
    from datetime import date, datetime

    assert date_to_sheet_serial(date(2026, 12, 25)) == 46381
    assert datetime_to_sheet_serial(datetime(2026, 12, 25, 12, 0, 0)) == 46381.5
