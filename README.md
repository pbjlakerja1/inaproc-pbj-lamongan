# inaproc-pbj-lamongan

Sistem otomasi ekstraksi dan monitoring realisasi PBJ Kabupaten Lamongan dari INAPROC.

## Status pengembangan

Repository saat ini berisi **uji ekstraksi awal** melalui antarmuka dashboard INAPROC menggunakan Playwright. Integrasi Google Sheets dan sinkronisasi harian belum diaktifkan.

## Uji ekstraksi manual melalui GitHub Actions

Workflow **INAPROC CSV extraction smoke test** hanya berjalan saat dipicu manual:

1. Buka tab **Actions** pada repository.
2. Pilih workflow **INAPROC CSV extraction smoke test**.
3. Klik **Run workflow**, gunakan branch `main`, lalu jalankan.
4. Buka hasil run dan periksa log pada langkah unit test serta ekstraksi.
5. Jika browser berhasil mengunduh CSV, ambil file dari bagian **Artifacts** bernama `inaproc-realisasi-csv-smoke-test`.

Artifact hanya disimpan selama 3 hari. CSV tidak dimasukkan ke commit repository.

Workflow membuka halaman realisasi dengan parameter tahun 2026, jenis instansi 4, dan kode instansi D174, lalu mencoba menekan kontrol **Download CSV** di halaman tersebut.

## Validasi yang dilakukan

- Header harus sama persis dengan 19 kolom CSV baseline, termasuk urutannya.
- Tahun anggaran harus 2026 dan nama instansi harus KAB. LAMONGAN.
- CSV tidak boleh kosong dan setiap baris harus mempunyai jumlah field sesuai header.
- `kode_paket` wajib terisi; duplikat hanya dilaporkan, tidak dihapus.
- `kode_rup` kosong tetap dipertahankan dan dihitung.
- Jumlah baris dibandingkan dengan baseline awal 8.382 baris sebagai informasi, bukan batas kelulusan.
- Belum ada konversi angka, deduplikasi transaksi, penulisan Google Sheets, ataupun publikasi dashboard.

## Menjalankan secara lokal

Persyaratan: Python 3.12 atau lebih baru.

1. Buat virtual environment dan aktifkan.
2. Install dependensi: `python -m pip install -r requirements.txt`.
3. Install Chromium: `python -m playwright install chromium`.
4. Salin `.env.example` menjadi `.env`. File ini hanya berisi parameter nonrahasia.
5. Jalankan: `python -m src.main`.

Variabel yang dapat diubah terdapat di `.env.example`. File `.env` tidak boleh dimasukkan ke Git.

## Batasan keamanan

- Ekstraksi hanya melalui navigasi browser dan kontrol unduhan yang terlihat pada dashboard.
- Kode tidak memanggil endpoint internal export, tidak membuat request signature, dan tidak memakai kembali nilai secret, nonce, atau signature.
- Tidak ada password, cookie, token, atau kredensial INAPROC dalam source code.
- Jika dashboard meminta autentikasi tambahan atau menolak otomasi, proses akan berhenti. Jangan mencoba melewati pembatasan; evaluasi mekanisme akses resmi.
- Workflow belum dijadwalkan harian. Jadwal baru diaktifkan setelah uji unduhan dan hasil validasi dikonfirmasi berhasil.
