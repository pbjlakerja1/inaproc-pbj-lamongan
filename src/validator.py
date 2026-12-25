"""Structural validation for the original INAPROC realisasi CSV export."""
from __future__ import annotations

import csv
from pathlib import Path

EXPECTED_COLUMNS = (
    "nama_instansi",
    "nama_satuan_kerja",
    "kode_paket",
    "kode_rup",
    "tahun_anggaran",
    "sumber_transaksi",
    "sumber_dana",
    "nama_penyedia",
    "metode_pengadaan",
    "jenis_pengadaan",
    "nama_paket",
    "status_paket",
    "tahapan_pengadaan",
    "is_tahun_jamak",
    "informasi_tahun_jamak",
    "nilai_pagu",
    "total_nilai",
    "nilai_pdn",
    "nilai_umk",
)


class CsvValidationError(ValueError):
    """Raised when an export fails a required structural/data check."""


def _clean(value: object) -> str:
    return " ".join(str(value or "").strip().split())


def inspect_csv(
    csv_path: Path,
    *,
    expected_year: int,
    expected_agency: str,
) -> dict[str, object]:
    """Validate without dropping, sorting, or deduplicating any row.

    kode_rup is intentionally not treated as a primary key. Duplicate
    kode_paket values are reported for review, not silently removed.
    """
    csv_path = Path(csv_path)
    if not csv_path.is_file() or csv_path.stat().st_size == 0:
        raise CsvValidationError(f"File tidak ada atau kosong: {csv_path}")

    row_count = 0
    years: set[str] = set()
    agencies: set[str] = set()
    package_codes: list[str] = []
    empty_rup = 0
    empty_status = 0
    empty_package_name = 0
    empty_agency = 0
    malformed_rows = 0

    try:
        with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            header = reader.fieldnames or []

            if tuple(header) != EXPECTED_COLUMNS:
                missing = [column for column in EXPECTED_COLUMNS if column not in header]
                extra = [column for column in header if column not in EXPECTED_COLUMNS]
                raise CsvValidationError(
                    "Header CSV tidak sesuai 19 kolom baseline. "
                    f"Jumlah kolom={len(header)}, missing={missing}, "
                    f"extra={extra}, urutan_sesuai={tuple(header) == EXPECTED_COLUMNS}."
                )

            for row in reader:
                row_count += 1
                if None in row or any(value is None for value in row.values()):
                    malformed_rows += 1

                year_value = _clean(row.get("tahun_anggaran"))
                agency_value = _clean(row.get("nama_instansi"))

                if year_value:
                    years.add(year_value)
                if agency_value:
                    agencies.add(agency_value)
                else:
                    empty_agency += 1

                package_code = _clean(row.get("kode_paket"))
                if package_code:
                    package_codes.append(package_code)

                if not _clean(row.get("kode_rup")):
                    empty_rup += 1
                if not _clean(row.get("status_paket")):
                    empty_status += 1
                if not _clean(row.get("nama_paket")):
                    empty_package_name += 1

    except UnicodeDecodeError as exc:
        raise CsvValidationError(
            "Encoding CSV tidak dapat dibaca sebagai UTF-8."
        ) from exc

    if row_count == 0:
        raise CsvValidationError("CSV memiliki header tetapi tidak memiliki baris data.")
    if malformed_rows:
        raise CsvValidationError(
            f"Ditemukan {malformed_rows} baris dengan jumlah field tidak sesuai."
        )
    if years != {str(expected_year)}:
        raise CsvValidationError(
            f"Tahun anggaran tidak sesuai. Diharapkan {expected_year}, "
            f"ditemukan {sorted(years)}."
        )
    if not agencies or any(
        value.casefold() != expected_agency.casefold() for value in agencies
    ):
        raise CsvValidationError(
            f"Nama instansi tidak sesuai. Diharapkan {expected_agency!r}, "
            f"ditemukan {sorted(agencies)}."
        )
    if empty_agency:
        raise CsvValidationError(
            f"Ditemukan {empty_agency} baris tanpa nama instansi."
        )
    if len(package_codes) != row_count:
        raise CsvValidationError(
            f"Ditemukan {row_count - len(package_codes)} baris tanpa kode_paket."
        )

    unique_package_codes = len(set(package_codes))
    return {
        "status": "valid",
        "rows": row_count,
        "baseline_rows_csv_awal": 8382,
        "selisih_dari_baseline": row_count - 8382,
        "columns": len(EXPECTED_COLUMNS),
        "tahun_anggaran": sorted(years),
        "nama_instansi": sorted(agencies),
        "kode_paket_terisi": len(package_codes),
        "kode_paket_unik": unique_package_codes,
        "kemunculan_duplikat_kode_paket": len(package_codes) - unique_package_codes,
        "kode_rup_kosong": empty_rup,
        "status_paket_kosong": empty_status,
        "nama_paket_kosong": empty_package_name,
        "deduplikasi_dilakukan": False,
    }
