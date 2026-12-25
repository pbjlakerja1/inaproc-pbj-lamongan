from __future__ import annotations

import csv

import pytest

from src.validator import EXPECTED_COLUMNS, CsvValidationError, inspect_csv


def _row(**overrides):
    row = {column: "" for column in EXPECTED_COLUMNS}
    row.update(
        {
            "nama_instansi": "KAB. LAMONGAN",
            "nama_satuan_kerja": "DINAS CONTOH",
            "kode_paket": "PKT-001",
            "kode_rup": "12345678",
            "tahun_anggaran": "2026",
            "nilai_pagu": "1000000",
            "total_nilai": "500000",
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


def test_blank_rup_is_preserved_and_duplicate_package_is_reported(tmp_path):
    path = tmp_path / "sample.csv"
    rows = [
        _row(kode_paket="PKT-001", kode_rup=""),
        _row(kode_paket="PKT-001", kode_rup="12345678"),
    ]
    _write_csv(path, rows)

    result = inspect_csv(
        path,
        expected_year=2026,
        expected_agency="KAB. LAMONGAN",
    )

    assert result["rows"] == 2
    assert result["kode_rup_kosong"] == 1
    assert result["kode_paket_unik"] == 1
    assert result["kemunculan_duplikat_kode_paket"] == 1
    assert result["deduplikasi_dilakukan"] is False


def test_rejects_wrong_year(tmp_path):
    path = tmp_path / "wrong-year.csv"
    _write_csv(path, [_row(tahun_anggaran="2025")])

    with pytest.raises(CsvValidationError, match="Tahun anggaran tidak sesuai"):
        inspect_csv(
            path,
            expected_year=2026,
            expected_agency="KAB. LAMONGAN",
        )


def test_rejects_wrong_header(tmp_path):
    path = tmp_path / "wrong-header.csv"
    path.write_text(
        "nama_instansi,nama_paket\nKAB. LAMONGAN,contoh\n",
        encoding="utf-8",
    )

    with pytest.raises(CsvValidationError, match="Header CSV tidak sesuai"):
        inspect_csv(
            path,
            expected_year=2026,
            expected_agency="KAB. LAMONGAN",
        )


def test_rejects_wrong_agency(tmp_path):
    path = tmp_path / "wrong-agency.csv"
    _write_csv(path, [_row(nama_instansi="KAB. GRESIK")])

    with pytest.raises(CsvValidationError, match="Nama instansi tidak sesuai"):
        inspect_csv(
            path,
            expected_year=2026,
            expected_agency="KAB. LAMONGAN",
        )
