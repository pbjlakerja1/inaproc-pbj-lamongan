# inaproc-pbj-lamongan

Sistem otomasi ekstraksi dan monitoring realisasi PBJ Kabupaten Lamongan dari INAPROC.

## Status pengembangan

Repository sekarang menyediakan:
- Ekstraksi CSV melalui tombol **Download CSV** pada dashboard INAPROC dengan Playwright.
- Validasi struktur dan konsistensi data sebelum publikasi.
- Workflow Windows **self-hosted runner** untuk menjalankan Chrome lokal dan Playwright.
- Ekstraksi CSV RUP melalui halaman RUP INAPROC dengan Playwright.
- Publisher Google Sheets ke tab `RAW_REALISASI`, `RAW_RUP`, dan `LOG_UPDATE`, lalu membangun tabel olahan untuk Looker Studio.

**Otomasi end-to-end belum dianggap aktif sampai runner Windows, kredensial Google Sheets, dan uji manual berhasil.** Jadwal harian dikunci oleh variable `ENABLE_DAILY_PIPELINE=true`, sehingga belum berjalan otomatis hanya karena workflow digabung ke `main`.

## Workflow ekstraksi harian Windows

File workflow: `.github/workflows/inaproc-windows-daily.yml`

- Runner: Windows x64 self-hosted, pada komputer yang sama dengan koneksi internet lokal yang sudah dapat membuka INAPROC.
- Browser: Google Chrome terpasang (`PLAYWRIGHT_BROWSER_CHANNEL=chrome`) yang dikendalikan Playwright dalam mode headless.
- Jadwal: setiap hari pukul **05.07 WIB**.
- Filter sumber realisasi: tahun 2026, jenis instansi 4, kode instansi D174.
- Filter sumber RUP: tahun 2026, jenis KLPD 4, kode instansi D174.
- Kedua CSV diunduh dan divalidasi sebelum publikasi ke Google Sheets.
- Trigger manual: **Actions → INAPROC daily extraction and Google Sheets update → Run workflow**.
- Trigger harian hanya aktif setelah variable repository `ENABLE_DAILY_PIPELINE` bernilai `true`.

Workflow hanya dipicu oleh jadwal atau tindakan manual, bukan oleh pull request. Runner harus didaftarkan pada repository ini saja, bukan dibuka untuk repository yang tidak dipercaya.

**Catatan keamanan karena repository saat ini bersifat public:** dokumentasi GitHub menyarankan self-hosted runner terutama untuk repository private. Workflow ini sengaja tidak memiliki trigger pull request dan hanya bisa menjalankan pekerjaan pada branch `main` melalui jadwal atau tindakan manual. Jangan menambahkan trigger `pull_request`, `pull_request_target`, atau workflow lain dari kode yang belum dipercaya ke runner Windows ini. Pertimbangkan mengubah repository menjadi private sebelum menyimpan runner yang memiliki akses ke jaringan atau file internal.

### A. Menambahkan self-hosted runner Windows

1. Pada GitHub repository, buka **Settings → Actions → Runners → New self-hosted runner**.
2. Pilih **Windows** dan arsitektur **x64**.
3. Di komputer Windows, buat folder `C:\actions-runner` dan buka PowerShell **Run as administrator** pada folder tersebut.
4. Ikuti perintah download dan konfigurasi yang ditampilkan GitHub. Token registrasi hanya berlaku sementara; jangan kirim atau commit token tersebut.
5. Saat proses konfigurasi menanyakan apakah runner akan dipasang sebagai Windows Service, pilih **Yes**. Pilih akun Windows yang sama dengan akun tempat Google Chrome terpasang, terutama bila Chrome dipasang hanya untuk satu pengguna.
6. Pastikan runner terlihat **Online** pada halaman Settings → Actions → Runners.
7. Pastikan komputer tersambung internet dan tidak masuk Sleep/Hibernate pada waktu 05.07 WIB.

GitHub menjalankan runner sebagai layanan Windows sehingga runner dapat aktif setelah Windows mulai, tanpa pengguna harus membuka terminal runner setiap hari. Komputer tetap harus menyala dan terhubung internet saat pekerjaan dijalankan.

Panduan resmi:
- https://docs.github.com/en/actions/how-tos/manage-runners/add-runners
- https://docs.github.com/en/actions/how-tos/manage-runners/configure-runners

### B. Menyiapkan Google Sheets

1. Buat atau gunakan satu Google Spreadsheet untuk data realisasi.
2. Pada Google Cloud Console, buat project dan aktifkan **Google Sheets API**.
3. Buat Service Account dan unduh key JSON.
4. Buka file JSON secara lokal, salin nilai `client_email`, lalu bagikan Google Spreadsheet kepada email tersebut dengan peran **Editor**.
5. Pada repository GitHub, buka **Settings → Secrets and variables → Actions**.
6. Tambahkan repository secret:
   - Nama: `GOOGLE_SERVICE_ACCOUNT_JSON`
   - Nilai: seluruh isi file JSON Service Account.
7. Tambahkan repository variable:
   - Nama: `GOOGLE_SPREADSHEET_ID`
   - Nilai: ID di antara `/d/` dan `/edit` pada URL Google Spreadsheet.

Jangan pernah menaruh JSON key, private key, token runner, cookie, atau kredensial di file repository, screenshot publik, log, maupun percakapan.

### C. Menjalankan pengujian pertama

Setelah runner Online dan secret/variable Google Sheets sudah dibuat:

1. Buka **Actions → INAPROC daily extraction and Google Sheets update**.
2. Klik **Run workflow** dan pilih branch `main`.
3. Periksa setiap langkah: instalasi dependency, unit test, unduh CSV, validasi, lalu publikasi Google Sheets.
4. Pastikan output akhir menyatakan `status: uploaded` dan jumlah baris sesuai dengan CSV.
5. Periksa Google Spreadsheet: tab `Realisasi_Terkini` berisi data terbaru dan tab `Log_Update` memiliki ringkasan hari tersebut.

Jika uji manual berhasil, buka **Settings → Secrets and variables → Actions → Variables** dan buat/ubah:
- Nama: `ENABLE_DAILY_PIPELINE`
- Nilai: `true`

Setelah itu workflow dijalankan setiap hari pukul 05.07 WIB. Untuk menonaktifkannya kembali, ubah variable tersebut menjadi `false` atau hapus variable.

### D. Struktur Google Sheets

**Tab `RAW_REALISASI`**
- Berisi seluruh baris terbaru dari CSV dengan 19 kolom sumber.
- `nilai_pagu`, `total_nilai`, `nilai_pdn`, `nilai_umk`, dan `tahun_anggaran` disimpan sebagai angka.
- `kode_paket` dan `kode_rup` tetap berupa teks supaya nol di depan tidak hilang.
- Tab yang sama diperbarui agar ID tab tidak berubah dan koneksi Looker Studio tetap mengarah ke tab yang sama.
- Baris lama di bagian bawah dibersihkan menggunakan nilai kosong dalam permintaan update yang sama; tidak ada operasi clear terpisah sebelum penulisan data.

**Tab `RAW_RUP`**
- Berisi 13 kolom ekspor RUP dari halaman Rencana Umum Pengadaan.
- `kode_rup` dipertahankan sebagai teks agar pencocokan tidak kehilangan format kode.
- `tahun_anggaran` dan `total_nilai` disimpan sebagai angka.
- Data mentah RUP diperbarui terpisah dari `RAW_REALISASI`.

**Tab `LOG_UPDATE`**
- Menyimpan satu ringkasan per tanggal lokal Asia/Jakarta.
- Memuat waktu update, jumlah baris, paket unik, duplikasi kode paket, kode RUP kosong, total pagu, total realisasi, PDN, UMK, dan selisih terhadap baseline 8.382 baris.
- Jika workflow diulang pada tanggal yang sama, baris tanggal itu diperbarui, bukan ditambahkan sebagai duplikat baru.

### E. Tabel olahan untuk Looker Studio

Setelah data RAW berhasil diperbarui, pipeline juga membangun:
- `CLEAN_REALISASI`: seluruh data realisasi dengan 19 kolom sumber, ditambah persentase realisasi, sisa pagu, dan indikator ketersediaan kode RUP.
- `REKAP_OPD`: agregasi jumlah paket, pagu, realisasi, PDN, UMK, persentase realisasi, dan paket tanpa kode RUP per satuan kerja.
- `MASTER_OPD`: daftar satuan kerja yang ditemukan pada snapshot realisasi.
- `CLEAN_RUP`: data RUP dengan nama satuan kerja dinormalisasi, diurutkan berdasarkan OPD dan nama paket.
- `DASHBOARD_RINGKASAN`: total nilai RUP, realisasi, persentase, sisa nilai, serta jumlah dan nilai paket yang dikecualikan.
- `DASHBOARD_OPD`: perbandingan nilai RUP dan realisasi per OPD.
- `DASHBOARD_CARA_PENGADAAN`: perbandingan Penyedia dan Swakelola.
- `DASHBOARD_METODE`: perbandingan RUP dan realisasi berdasarkan metode pengadaan.

Untuk Looker Studio, gunakan empat tab `DASHBOARD_*` sebagai sumber utama grafik dan kartu KPI. `CLEAN_REALISASI`, `CLEAN_RUP`, `REKAP_OPD`, dan `LOG_UPDATE` tetap tersedia untuk detail dan pemeriksaan data.

Tab `REKAP_JENIS` dan `REKAP_RUP_REALISASI` tidak digunakan. `DASHBOARD_*` diperbarui setelah data RUP dan realisasi berhasil diunggah. Realisasi Tender, Non Tender/Pencatatan Non Tender, dan Seleksi dengan `tahapan_pengadaan` yang memuat `Pemilihan Selesai` dikecualikan dari seluruh rekap realisasi; paket tersebut tetap dihitung pada nilai RUP. Nilai realisasi yang tidak dapat dipetakan ke cara pengadaan melalui Kode RUP tetap masuk ke total keseluruhan dan ditampilkan sebagai `Tidak Terpetakan` pada rekap Penyedia/Swakelola. Tab `REKAP_BULAN` belum dibangun karena CSV realisasi saat ini tidak memuat tanggal transaksi.

## Validasi yang dilakukan

- Header harus sama persis dengan 19 kolom CSV baseline, termasuk urutannya.
- Tahun anggaran harus 2026 dan nama instansi harus KAB. LAMONGAN.
- CSV tidak boleh kosong dan setiap baris harus mempunyai jumlah field sesuai header.
- `kode_paket` wajib terisi; duplikat hanya dilaporkan, tidak dihapus.
- `kode_rup` kosong tetap dipertahankan dan dihitung.
- Jumlah baris dibandingkan dengan baseline awal 8.382 baris sebagai informasi, bukan batas kelulusan.
- Jika ekstraksi atau validasi gagal, proses berhenti sebelum Google Sheets disentuh.
- Google Sheets tidak dikosongkan lebih dulu sebelum upload. Publisher memperbarui tab data terkini melalui satu permintaan update range.

## Uji ekstraksi manual melalui GitHub-hosted runner

Workflow **INAPROC CSV extraction smoke test** tetap tersedia untuk diagnosis pada `ubuntu-latest`:
1. Buka tab **Actions**.
2. Pilih workflow **INAPROC CSV extraction smoke test**.
3. Klik **Run workflow** dan pilih branch `main`.
4. Jika berhasil mengunduh CSV, file tersedia pada artifact `inaproc-realisasi-csv-smoke-test` selama 3 hari.

Pengujian GitHub-hosted runner sebelumnya mendapatkan HTTP 403 dari lapisan keamanan INAPROC. Workflow ini hanya alat diagnosis, bukan jalur ekstraksi harian yang direkomendasikan.

## Uji kompatibilitas CloakBrowser di GitHub Actions

Workflow **CloakBrowser compatibility smoke test** hanya memastikan package dan Chromium CloakBrowser dapat diinstal serta dijalankan pada runner Ubuntu GitHub Actions.

Workflow hanya membuka `https://example.com`. Workflow **tidak mengakses INAPROC**, tidak menjalankan ekspor CSV, dan tidak mencoba melewati challenge atau kontrol akses situs lain. Hasil berhasil hanya membuktikan kompatibilitas instalasi/runtime CloakBrowser pada runner, bukan bahwa INAPROC dapat diakses.

## Browserless: status dan batasan

Workflow Browserless yang tersedia saat ini memakai endpoint `/function` untuk menguji navigasi dashboard secara read-only. Endpoint tersebut **bukan** Site Unblocking API.

Endpoint Browserless untuk menangani bot detection tidak diintegrasikan ke target INAPROC dalam repository ini. Penggunaannya terhadap layanan INAPROC harus mendapat persetujuan/otorisasi tertulis dari pengelola layanan terlebih dahulu. Browserless juga memakai unit untuk sesi browser dan lalu lintas proxy, sehingga bukan solusi tanpa biaya dan tidak menjamin ekspor akan berhasil.

Rujukan teknis:
- https://docs.browserless.io/rest-apis/unblock
- https://docs.browserless.io/overview/unit-consumption

## Menjalankan secara lokal

Persyaratan: Python 3.12 atau lebih baru.

1. Buat virtual environment dan aktifkan.
2. Install dependensi: `python -m pip install -r requirements.txt`.
3. Install browser: `python -m playwright install chromium`.
4. Salin `.env.example` menjadi `.env`. File ini hanya berisi parameter nonrahasia.
5. Jalankan: `python -m src.main`.

Untuk menguji penggunaan Chrome Stable yang terpasang, set `PLAYWRIGHT_BROWSER_CHANNEL=chrome`. Ini menggunakan executable Google Chrome yang tersedia, bukan menyalin profil, cookie, atau sesi pribadi Chrome pengguna.

Untuk menjalankan upload lokal, siapkan `GOOGLE_SERVICE_ACCOUNT_JSON` dan `GOOGLE_SPREADSHEET_ID` secara aman lalu set `UPLOAD_TO_GOOGLE_SHEETS=true`. Jangan menyimpan file credential JSON ke repository.

## Batasan keamanan

- Ekstraksi hanya melalui navigasi browser dan kontrol unduhan yang terlihat pada dashboard.
- Kode tidak memanggil endpoint internal export, tidak membuat request signature, dan tidak mencoba melewati challenge atau kontrol akses.
- Tidak ada password, cookie, token, atau kredensial INAPROC dalam source code.
- Jika dashboard meminta autentikasi tambahan atau menolak otomasi, proses akan berhenti; mintalah mekanisme akses resmi kepada pengelola layanan.
- Self-hosted runner menjalankan kode repository pada PC sendiri. Jangan menambahkan trigger `pull_request` untuk menjalankannya dan batasi runner pada repository yang dipercaya.
