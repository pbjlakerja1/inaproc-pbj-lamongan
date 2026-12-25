from __future__ import annotations

import csv

from src.rup_pipeline import (
    RUP_COLUMNS,
    _build_clean_rup_table,
    _build_rup_realisasi_match,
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


def _real(**overrides):
    row = {
        "nama_instansi": "KAB. LAMONGAN",
        "nama_satuan_kerja": "DINAS A - 1.01.0.00.0.00.01.0000",
        "kode_paket": "PKT001",
        "kode_rup": "12345678",
        "tahun_anggaran": "2026",
        "nama_paket": "Paket Realisasi A",
        "total_nilai": "400.000",
        "nilai_pagu": "1.000.000",
        "nilai_pdn": "0",
        "nilai_umk": "0",
    }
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


def test_match_table_is_full_outer_join_and_sums_realization_by_rup_code():
    table = _build_rup_realisasi_match(
        [
            _rup(kode_rup="111", total_nilai="1.000.000"),
            _rup(kode_rup="222", total_nilai="2.000.000", nama_paket="RUP Only"),
        ],
        [
            _real(kode_rup="111", kode_paket="PKT001", total_nilai="400.000"),
            _real(kode_rup="111", kode_paket="PKT002", total_nilai="100.000"),
            _real(kode_rup="333", kode_paket="PKT003", total_nilai="250.000"),
            _real(kode_rup="", kode_paket="PKT004", total_nilai="50.000"),
        ],
    )
    by_code = {row[0]: row for row in table[1:]}
    matched = by_code["111"]
    assert matched[7] == 1
    assert matched[8] == 1000000
    assert matched[9] == 2
    assert matched[10] == 500000
    assert matched[14] == "Ada RUP dan Realisasi"
    assert by_code["222"][14] == "Hanya RUP"
    assert by_code["333"][14] == "Hanya Realisasi"
    no_code = [row for row in table[1:] if row[14] == "Realisasi Tanpa Kode RUP"]
    assert len(no_code) == 1
    assert no_code[0][13] == "PKT004"
