from __future__ import annotations

from src import dashboard_builder as builder


class FakeWorksheet:
    def __init__(self, records):
        self.records = records

    def get_all_records(self, default_blank=""):
        return self.records


class FakeSpreadsheet:
    def __init__(self, rup, realization):
        self.tabs = {
            "RAW_RUP": FakeWorksheet(rup),
            "RAW_REALISASI": FakeWorksheet(realization),
        }

    def worksheet(self, title):
        return self.tabs[title]


def test_unclassified_source_method_values_are_grouped_together():
    assert builder._method("Dikecualikan") == "Lainnya/Tidak Terklasifikasi"
    assert builder._method("Tidak terdefinisi pada sumber data") == "Lainnya/Tidak Terklasifikasi"


def test_excludes_only_tender_non_tender_and_selection_at_pemilihan_selesai():
    assert builder._is_excluded_realization({
        "metode_pengadaan": "Tender",
        "tahapan_pengadaan": "Pemilihan Selesai",
    })
    assert builder._is_excluded_realization({
        "metode_pengadaan": "Non Tender",
        "tahapan_pengadaan": "Pemilihan Selesai",
    })
    assert builder._is_excluded_realization({
        "metode_pengadaan": "Seleksi",
        "tahapan_pengadaan": "Pemilihan Selesai",
    })
    assert not builder._is_excluded_realization({
        "metode_pengadaan": "Tender",
        "tahapan_pengadaan": "Kontrak Selesai",
    })
    assert not builder._is_excluded_realization({
        "metode_pengadaan": "E-Purchasing",
        "tahapan_pengadaan": "Pemilihan Selesai",
    })


def test_builds_dashboard_tables_with_excluded_realization_and_rup_method_mapping(monkeypatch):
    rup = [
        {
            "kode_rup": "001",
            "nama_satuan_kerja": "DINAS A - 123",
            "cara_pengadaan": "Penyedia",
            "metode_pengadaan": "E-Purchasing",
            "total_nilai": 100,
        },
        {
            "kode_rup": "002",
            "nama_satuan_kerja": "DINAS A",
            "cara_pengadaan": "Swakelola",
            "metode_pengadaan": "Pencatatan Swakelola",
            "total_nilai": 200,
        },
        {
            "kode_rup": "003",
            "nama_satuan_kerja": "DINAS B",
            "cara_pengadaan": "Penyedia",
            "metode_pengadaan": "Tender",
            "total_nilai": 300,
        },
    ]
    realization = [
        {
            "kode_rup": "001",
            "nama_satuan_kerja": "DINAS A",
            "metode_pengadaan": "E-Purchasing",
            "tahapan_pengadaan": "Transaksi Selesai",
            "total_nilai": 40,
        },
        {
            "kode_rup": "002",
            "nama_satuan_kerja": "DINAS A",
            "metode_pengadaan": "",
            "tahapan_pengadaan": "",
            "total_nilai": 50,
        },
        {
            "kode_rup": "003",
            "nama_satuan_kerja": "DINAS B",
            "metode_pengadaan": "Tender",
            "tahapan_pengadaan": "Pemilihan Selesai",
            "total_nilai": 250,
        },
        {
            "kode_rup": "003",
            "nama_satuan_kerja": "DINAS B",
            "metode_pengadaan": "Tender",
            "tahapan_pengadaan": "Kontrak Selesai",
            "total_nilai": 30,
        },
    ]
    written = {}

    def capture(_spreadsheet, title, rows):
        written[title] = rows
        return len(rows) - 1

    monkeypatch.setattr(builder, "_replace_table", capture)
    result = builder.build_dashboard_tables(FakeSpreadsheet(rup, realization))

    summary = written["DASHBOARD_RINGKASAN"][1]
    assert summary[2] == 3
    assert summary[3] == 600
    assert summary[4] == 3
    assert summary[5] == 120
    assert summary[6] == 0.2
    assert summary[8] == 1
    assert summary[9] == 250

    opd = {row[0]: row for row in written["DASHBOARD_OPD"][1:]}
    assert opd["DINAS A"][2] == 90
    assert opd["DINAS B"][2] == 30

    cara = {row[0]: row for row in written["DASHBOARD_CARA_PENGADAAN"][1:]}
    assert cara["Penyedia"][2] == 70
    assert cara["Swakelola"][2] == 50

    method = {row[0]: row for row in written["DASHBOARD_METODE"][1:]}
    assert method["E-Purchasing"][2] == 40
    assert method["Pencatatan Swakelola"][2] == 50
    assert method["Tender"][2] == 30

    assert result["realization_filter"]["excluded_rows"] == 1
    assert result["realization_filter"]["excluded_value"] == 250
