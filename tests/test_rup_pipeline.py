from __future__ import annotations

import csv

from src.rup_pipeline import (
    RUP_COLUMNS,
    _build_clean_rup_table,
    read_and_validate_rup_csv,
)


def _rup(**overrides):
    row = {column: "" for column in RUP_COLUMNS}
    row.update({
        "nama_instansi": "KAB. LAMONGAN",
        "nama_satuan_kerja": "DINAS A - 1.01.0.00.0.00.01.0000",
        "tahun_anggaran": "2026",
        "cara_pengadaan": "Penyedia",
        "metode_pengadaan": "E-Purchasing",
        "jenis_pengadaan": "Barang",
        "nama_paket": "Paket RUP A",
        "kode_rup": "12345678",
        "total_nilai": "1.000.000",
    })
    row.update(overrides)
    return row


def test_rup_csv_validates_expected_schema_and_preserves_codes(tmp_path):
    path = tmp_path / "rup.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=RUP_COLUMNS)
        writer.writeheader()
        writer.writerow(_rup(kode_rup="00123456"))

    values, records, summary = read_and_validate_rup_csv(
        path, expected_year=2026, expected_agency="KAB. LAMONGAN"
    )

    assert len(records) == 1
    assert records[0]["kode_rup"] == "00123456"
    assert values[1][7] == "00123456"
    assert values[1][-1] == 1000000
    assert summary["kode_rup_unik"] == 1


def test_clean_rup_normalizes_satker_and_sorts_by_opd_then_package():
    table = _build_clean_rup_table([
        _rup(kode_rup="0003", nama_satuan_kerja="DINAS Z - 12345", nama_paket="Z Paket"),
        _rup(kode_rup="0002", nama_satuan_kerja="DINAS A -", nama_paket="B Paket"),
        _rup(kode_rup="0001", nama_satuan_kerja="DINAS A - 12345", nama_paket="A Paket"),
    ])
    satker_col = RUP_COLUMNS.index("nama_satuan_kerja")
    package_col = RUP_COLUMNS.index("nama_paket")
    assert [row[satker_col] for row in table[1:]] == ["DINAS A", "DINAS A", "DINAS Z"]
    assert [row[package_col] for row in table[1:]] == ["A Paket", "B Paket", "Z Paket"]
