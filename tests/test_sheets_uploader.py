from __future__ import annotations

import csv

import pytest

from src.sheets_uploader import (
    GoogleSheetsUploadError,
    parse_indonesian_number,
    read_csv_for_sheets,
    _is_blank_row,
    format_display_header,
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
