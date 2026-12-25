from __future__ import annotations

from src.analytics_builder import (
    _build_clean_table,
    _build_jenis_table,
    _build_opd_table,
    normalize_satker_name,
)
from src.validator import EXPECTED_COLUMNS


def _record(**overrides):
    record = {column: "" for column in EXPECTED_COLUMNS}
    record.update({
        "nama_instansi": "KAB. LAMONGAN",
        "nama_satuan_kerja": "DINAS A",
        "kode_paket": "000001",
        "kode_rup": "000010",
        "tahun_anggaran": "2026",
        "jenis_pengadaan": "Barang",
        "nilai_pagu": "1.000.000",
        "total_nilai": "400.000",
        "nilai_pdn": "300.000",
        "nilai_umk": "100.000",
    })
    record.update(overrides)
    return record


def test_clean_table_adds_percentage_remaining_and_rup_status():
    table = _build_clean_table([
        _record(),
        _record(kode_paket="000002", kode_rup="", nilai_pagu="0", total_nilai="0"),
    ])

    assert table[0][-3:] == [
        "Persentase Realisasi",
        "Sisa Pagu",
        "Status Kode RUP",
    ]
    assert table[1][-3] == 0.4
    assert table[1][-2] == 600000
    assert table[1][-1] == "Ada Kode RUP"
    assert table[2][-3] == ""
    assert table[2][-2] == 0
    assert table[2][-1] == "Kode RUP Kosong"


def test_opd_summary_groups_packages_and_sums_amounts():
    table = _build_opd_table([
        _record(),
        _record(kode_paket="000002", nama_satuan_kerja="DINAS A",
                nilai_pagu="2.000.000", total_nilai="1.000.000", kode_rup=""),
        _record(kode_paket="000003", nama_satuan_kerja="DINAS B"),
    ])

    assert table[0] == [
        "Nama Satuan Kerja",
        "Jumlah Paket",
        "Total Nilai Pagu",
        "Total Nilai Realisasi",
        "Total Nilai PDN",
        "Total Nilai UMK",
        "Persentase Realisasi",
        "Paket Tanpa Kode RUP",
    ]
    dinas_a = next(row for row in table[1:] if row[0] == "DINAS A")
    assert dinas_a[1] == 2
    assert dinas_a[2] == 3000000
    assert dinas_a[3] == 1400000
    assert dinas_a[6] == 1400000 / 3000000
    assert dinas_a[7] == 1


def test_jenis_summary_groups_by_procurement_type():
    table = _build_jenis_table([
        _record(),
        _record(kode_paket="000002", jenis_pengadaan="Jasa Konsultansi"),
        _record(kode_paket="000003", jenis_pengadaan="Barang"),
    ])

    barang = next(row for row in table[1:] if row[0] == "Barang")
    assert barang[1] == 2
    assert barang[2] == 2000000
    assert barang[3] == 800000


def test_normalize_satker_name_removes_dotted_numeric_and_empty_suffix():
    assert normalize_satker_name("DINAS KESEHATAN - 1.02.0.00.0.00.02.0000") == "DINAS KESEHATAN"
    assert normalize_satker_name("BAGIAN PBJ - 324639") == "BAGIAN PBJ"
    assert normalize_satker_name("PUSKESMAS TURI -") == "PUSKESMAS TURI"


def test_clean_table_normalizes_opd_and_sorts_rows():
    table = _build_clean_table([
        _record(kode_paket="000003", nama_satuan_kerja="DINAS Z - 1.02.0.00.0.00.02.0000", nama_paket="Z Paket"),
        _record(kode_paket="000002", nama_satuan_kerja="DINAS A -", nama_paket="B Paket"),
        _record(kode_paket="000001", nama_satuan_kerja="DINAS A - 324639", nama_paket="A Paket"),
    ])

    name_col = EXPECTED_COLUMNS.index("nama_satuan_kerja")
    package_name_col = EXPECTED_COLUMNS.index("nama_paket")
    assert [row[name_col] for row in table[1:]] == [
        "DINAS A", "DINAS A", "DINAS Z"
    ]
    assert [row[package_name_col] for row in table[1:]] == [
        "A Paket", "B Paket", "Z Paket"
    ]


def test_opd_summary_merges_same_name_with_different_satker_codes():
    table = _build_opd_table([
        _record(kode_paket="000001", nama_satuan_kerja="PUSKESMAS NGIMBANG -"),
        _record(kode_paket="000002", nama_satuan_kerja="PUSKESMAS NGIMBANG - 1.02.0.00.0.00.02.0049"),
    ])

    assert len(table) == 2
    assert table[1][0] == "PUSKESMAS NGIMBANG"
    assert table[1][1] == 2
