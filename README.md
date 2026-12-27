# Dashboard ABSA Refleksi Belajar — Terintegrasi

Dashboard Flask untuk alur analisis refleksi belajar Informatika menggunakan artefak LDA (K=9) dan SVM dari notebook penelitian.

## Tampilan v7

Antarmuka menggunakan palet emerald–blue, navigasi yang disederhanakan, kartu ringkasan, tabel yang lebih lapang, serta penyesuaian layout untuk layar ponsel. Perubahan tampilan tidak mengubah pipeline LDA–SVM atau aturan metodologi pada v6.

## Fitur

- Login dan pengaturan akun admin pertama melalui browser.
- Admin dapat membuat akun guru. Guru hanya dapat melihat sesi analisis miliknya; admin dapat melihat seluruh sesi.
- Unggah CSV/XLS/XLSX dalam format sumber apa adanya.
- Pemetaan kolom interaktif untuk format data lebar (misalnya ekspor Google Forms): pilih identitas siswa, kelas, materi, dan beberapa kolom jawaban.
- Konversi format lebar menjadi format internal satu baris per jawaban.
- Preprocessing, LDA K=9, threshold topik 0,20, pemetaan topik ke lima aspek, dan klasifikasi SVM menggunakan artefak model.
- Ringkasan distribusi aspek, distribusi prediksi sentimen, pratinjau hasil, dan riwayat sesi.

## Catatan metodologi penting

1. Pemetaan topik mengikuti notebook final: T0/T1/T5/T6 ke Pemahaman Materi Informatika; T2 ke Faktor Pendukung dan Penghambat Pembelajaran; T3 ke Respons Afektif terhadap Pembelajaran; T7 ke Kejelasan Penyampaian Materi; T8 ke Kolaborasi Siswa. T4 tidak dipetakan otomatis.
2. Ambang probabilitas topik adalah 0,20. Pasangan jawaban–aspek digabung berdasarkan ID jawaban dan aspek, dengan probabilitas tertinggi sebagai representasi pasangan.
3. SVM menerima jawaban asli utuh sebagai `Konteks_Aspek`, mengikuti notebook. Model merupakan klasifikasi biner dengan kelas Positif dan Negatif; label Netral dan Tidak Dapat Ditentukan tetap berada pada ranah anotasi manual dan tidak boleh ditampilkan sebagai keluaran SVM.
4. Evaluasi performa model harus menggunakan data uji dan label acuan yang ditetapkan pada notebook penelitian. Dashboard ini tidak menghitung akurasi dari prediksi data baru tanpa label acuan.
5. Pemilihan kolom jawaban dilakukan oleh pengguna. Pastikan hanya kolom refleksi yang dipilih; jangan memilih timestamp, email, nama, atau nomor presensi sebagai kolom jawaban.
6. Kolom identitas siswa sebaiknya menggunakan ID atau nomor presensi yang stabil. Bila memilih email/nama, data pribadi tersebut akan ikut tersimpan pada berkas internal hasil pemrosesan.

## Persyaratan

- Python 3.11 direkomendasikan.
- Artefak `models/model_lda.joblib` dan `models/model_svm.joblib` harus berasal dari eksekusi notebook final yang sama. Paket ini memvalidasi struktur LDA K=9 dan kelas SVM biner, tetapi validasi struktur saja tidak membuktikan asal-usul artefak.
- Dependensi pada `requirements.txt`.

## Instalasi Windows PowerShell

Buka PowerShell pada folder proyek:

```powershell
py -3.11 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python run.py
```

Buka `http://127.0.0.1:5000`.

## Akun pertama

Jika database belum memiliki pengguna, halaman login menampilkan tautan **Buat akun admin pertama**. Formulir sudah diisi contoh username `user`, email `user@example.com`, dan password `password`. Password contoh memenuhi batas minimal 8 karakter untuk penggunaan lokal saja. Ganti dengan password kuat sebelum aplikasi digunakan di jaringan atau lingkungan produksi.

Setelah admin dibuat, halaman setup pertama otomatis terkunci. Admin dapat membuat akun guru dari menu **Pengguna**.

## Alur penggunaan

1. Login sebagai admin atau guru.
2. Buka **Data Refleksi** dan unggah file sumber CSV/Excel.
3. Pada halaman pemetaan, pilih kolom identitas siswa (opsional), kelas, materi pertemuan, dan satu atau beberapa kolom jawaban refleksi.
4. Klik **Proses data dengan LDA–SVM**.
5. Periksa ringkasan, distribusi aspek, prediksi sentimen, dan pratinjau hasil.

## Lokasi data

- Database SQLite dibuat saat aplikasi pertama dijalankan di `instance/`.
- File unggahan dan hasil disimpan pada `private_storage/`.
- Artefak model disimpan pada `models/`.

ZIP distribusi tidak menyertakan database aktif, riwayat sesi, atau isi `private_storage/` dari lingkungan pengembangan. Data tersebut sengaja dikeluarkan agar berkas siswa dan akun lokal tidak ikut terbawa. Folder penyimpanan akan dibuat/digunakan oleh aplikasi saat dijalankan.

## Batas verifikasi

Paket revisi telah diperiksa untuk sintaks Python, kompilasi 13 template Jinja, inventaris 20 rute Flask (tetap sama dengan paket awal), dan struktur ZIP. Artefak joblib dapat dimuat dan strukturnya sesuai, tetapi uji prediksi end-to-end tidak dapat dinyatakan lulus pada lingkungan pemeriksaan ini karena runtime lokal menggunakan scikit-learn 1.8.0 (berbeda dari versi serialisasi 1.9.1) dan paket Sastrawi belum terpasang. Instal dependensi dari `requirements.txt` pada Python 3.11 sebelum melakukan uji inferensi; pengujian login, CRUD akun, CRUD data refleksi, riwayat, unggah file, dan persistensi tetap perlu dilakukan di lingkungan pengguna. Asal-usul artefak dari eksekusi notebook tertentu juga belum dapat dibuktikan hanya dari file `.joblib`.

## Fitur Rekomendasi Pembelajaran (revisi audit)
Setelah inferensi LDA–SVM berhasil, halaman Hasil Analisis menampilkan tombol **Lihat Rekomendasi Pembelajaran**. Halaman rekomendasi menyajikan lima aspek resmi, distribusi prediksi biner Positif/Negatif per aspek, draf tindak lanjut, serta maksimal empat contoh jawaban yang dipilih dari prediksi kedua kelas (maksimal dua contoh per kelas). Contoh tersebut bukan shortlist bukti manual dari `audit_bukti_rekomendasi.xlsx` dan belum ditetapkan sebagai kutipan utama penelitian.

Notebook juga menghasilkan distribusi anotasi manual empat label dan lembar `Bukti_Terpilih` serta `Sintesis_Rekomendasi` pada `audit_bukti_rekomendasi.xlsx`. Dashboard inferensi data baru tidak memuat lembar kerja tersebut secara otomatis; anotasi manual, alasan anotasi, dan sintesis peneliti harus tetap diperiksa secara terpisah. Rekomendasi dashboard hanya draf berbasis jumlah prediksi SVM, bukan kesimpulan kausal, bukan evaluasi efektivitas, dan bukan rekomendasi final penelitian.

Jika inferensi belum dijalankan atau berkas hasil tidak memiliki kolom `Aspek` dan `Prediksi_SVM`, halaman rekomendasi tidak akan dibuat dan pengguna diarahkan kembali ke hasil analisis.


## Deployment online (Render)

Paket ini menyertakan `render.yaml`, `Procfile`, `runtime.txt`, dan konfigurasi Gunicorn. Konfigurasi Render menggunakan persistent disk pada `/var/data` agar database SQLite dan file unggahan/hasil tidak hilang saat instance direstart atau dideploy ulang. Layanan dengan persistent disk memerlukan paket Render berbayar; jangan mengganti ke filesystem sementara jika data analisis harus dipertahankan.

### Langkah publikasi

1. Ekstrak folder proyek dan buat repository GitHub **private**. Jangan unggah `.env`, database, data siswa, atau isi `private_storage/`. File model di `models/` harus disertakan karena diperlukan saat inferensi.
2. Push isi folder `dashboard_absa_foundation` ke branch utama repository. Pastikan `render.yaml` berada di root repository.
3. Di Render, pilih **New → Blueprint**, hubungkan repository tersebut, lalu tinjau layanan `dashboard-absa-refleksi` dan persistent disk sebelum membuatnya.
4. Setelah deploy selesai, buka URL `onrender.com` yang diberikan Render. Buat akun admin pertama dari tautan setup. Gunakan username dan password kuat yang unik.
5. Login, buat akun guru dari menu Pengguna, lalu uji unggah satu file uji tanpa data pribadi terlebih dahulu. Pastikan proses LDA–SVM, halaman hasil, rekomendasi, dan unduhan/penyimpanan berfungsi.

### Catatan penting sebelum data penelitian dimasukkan

- Simpan repository sebagai **private**. Jangan commit file data siswa, hasil analisis berisi identitas, `.env`, atau database.
- Render persistent disk menyimpan database dan file unggahan pada volume, tetapi tetap lakukan backup berkala.
- `SECRET_KEY` dibuat otomatis oleh konfigurasi Blueprint. Jangan menggantinya dengan nilai contoh atau mengirimkannya ke orang lain.
- Jika model `.joblib` dibuat dengan versi scikit-learn berbeda dari versi di `requirements.txt`, uji inferensi dan kompatibilitas artefak sebelum deployment publik.
- Jangan gunakan akun/password contoh untuk server online. Setup admin pertama dilakukan melalui halaman setup; setelah akun dibuat, halaman tersebut terkunci otomatis.
- Deployment tidak dianggap selesai hanya karena URL terbuka. Lakukan uji login, hak akses admin/guru, unggah, inferensi, rekomendasi, dan persistensi setelah restart.

### Batas layanan hosting

Konfigurasi `render.yaml` menggunakan paket `starter` karena aplikasi menyimpan database dan file hasil secara persisten. Biaya dan ketersediaan paket dapat berubah, sehingga periksa harga Render sebelum mengonfirmasi pembuatan layanan. Jika ingin hosting gratis, diperlukan kompromi: penyimpanan lokal dapat terhapus dan tidak cocok untuk menyimpan data penelitian secara berkelanjutan.


## Pengelolaan CRUD (versi pembaruan)

- **Akun (admin):** tambah, lihat, edit username/email/peran, reset kata sandi, aktif/nonaktif, dan hapus dengan perlindungan akun admin terakhir serta riwayat.
- **Data refleksi:** lihat, tambah, edit, dan hapus jawaban pada data normalisasi per sesi. Setiap perubahan data menyimpan CSV sumber normalisasi dan mencoba menjalankan ulang inferensi LDA–SVM.
- **Hasil analisis:** lihat ringkasan/pratinjau, unduh CSV hasil dan tabel pendukung, serta jalankan ulang analisis dari data refleksi tersimpan. Hasil model tidak disediakan sebagai kolom yang dapat diedit manual karena hasil tersebut harus konsisten dengan data masukan dan proses inferensi.
- **Riwayat:** lihat semua sesi yang boleh diakses, ubah nama sesi, buka data/hasil, dan hapus satu sesi beserta direktori berkasnya.
- **Hak akses:** guru hanya mengelola sesi miliknya; administrator dapat mengakses sesi semua pengguna. Rute mutasi menggunakan POST dan token CSRF.

Catatan: file unggahan asli tidak dipertahankan sebagai salinan terpisah. Pengelolaan data refleksi dilakukan pada `normalized_input.csv` yang dibentuk setelah pemetaan kolom. Simpan arsip file sumber asli secara terpisah apabila dibutuhkan untuk audit atau pemulihan.

---

## Deployment Vercel + Supabase

Versi deployment ini mempertahankan Flask, template, CSS, serta artefak LDA/SVM. Database menggunakan Supabase PostgreSQL dan berkas sesi menggunakan Supabase Storage melalui protokol S3. Jangan mengandalkan filesystem Vercel untuk data persisten.

### 1. Siapkan Supabase

1. Buat project Supabase dan pilih region Singapore bila tersedia (agar dekat dengan region function Vercel `sin1`).
2. Buka **Project Settings → Database → Connect**, pilih **Transaction pooler**, lalu salin connection string port `6543`. Ganti password placeholder dan URL-encode karakter khusus pada password.
3. Buka **Storage**, buat bucket bernama `dashboard-files` dan biarkan bucket **Private**.
4. Buka **Storage → S3 Configuration**, aktifkan S3 protocol, lalu buat S3 access key. Salin endpoint, region, Access Key ID, dan Secret Access Key. Secret biasanya hanya ditampilkan saat dibuat.

S3 access key memberikan akses server-side luas ke Storage dan melewati RLS. Simpan hanya di Environment Variables Vercel, jangan di browser atau repository.

### 2. Import repository ke Vercel

1. Upload isi folder proyek ini ke repository GitHub baru (jangan upload `.env`).
2. Di Vercel, pilih **Add New → Project**, import repository tersebut.
3. Framework akan dideteksi sebagai Flask/Python. Jangan set Build Command atau Output Directory khusus.
4. Pastikan Root Directory adalah folder yang berisi `index.py`, `requirements.txt`, `vercel.json`, `app/`, dan `models/`.

### 3. Tambahkan Environment Variables Vercel

Tambahkan untuk Production (dan Preview bila diperlukan):

| Variable | Nilai |
|---|---|
| `SECRET_KEY` | String acak panjang, minimal 32 karakter |
| `DATABASE_URL` | Connection string Supabase Transaction pooler port `6543` |
| `STORAGE_BACKEND` | `s3` |
| `SUPABASE_S3_ENDPOINT` | Endpoint S3 dari Supabase, biasanya `https://PROJECT_REF.storage.supabase.co/storage/v1/s3` |
| `SUPABASE_S3_REGION` | Region persis dari S3 Configuration Supabase |
| `SUPABASE_S3_ACCESS_KEY` | S3 Access Key ID |
| `SUPABASE_S3_SECRET_KEY` | S3 Secret Access Key |
| `SUPABASE_S3_BUCKET` | `dashboard-files` |
| `COOKIE_SECURE` | `true` |
| `MAX_CONTENT_LENGTH_MB` | `4` |

Jangan menggunakan Supabase `anon key` atau `service_role key` sebagai kredensial S3. Gunakan pasangan S3 Access Key ID dan Secret Access Key.

### 4. Deploy dan buat admin

1. Klik **Deploy**. Aplikasi akan membuat tabel database saat startup pertama (`AUTO_CREATE_DB=true` secara default).
2. Buka URL deployment. Jika belum ada pengguna, buka `/setup-admin` untuk membuat admin pertama.
3. Login, buat akun guru dari menu Pengguna, lalu uji unggah dataset kecil terlebih dahulu.
4. Uji juga edit data refleksi, jalankan ulang analisis, download CSV, hapus hasil, dan hapus sesi untuk memastikan operasi Storage bekerja.

### Batasan yang perlu diketahui

- Vercel membatasi ukuran request body Function sekitar 4.5 MB. Konfigurasi aplikasi dibatasi 4 MB agar unggahan tidak gagal di lapisan platform. Dataset yang lebih besar memerlukan pola direct-to-Supabase upload (unggah browser langsung ke Storage dengan signed upload URL), bukan upload melewati Flask.
- Fungsi diberi `maxDuration` 300 detik. Analisis yang melampaui batas waktu Function tetap akan dihentikan oleh Vercel.
- `db.create_all()` membantu membuat tabel baru, tetapi tidak menggantikan migrasi schema untuk perubahan model di masa depan.
- Model `.joblib` harus tetap ada di `models/` dan versi scikit-learn harus sesuai dengan versi saat model diserialisasi (`1.9.1` pada manifest paket ini).
- Filesystem Function bersifat sementara. Semua berkas upload dan hasil analisis disimpan di bucket Supabase, sedangkan file model bersifat read-only di bundle deployment.
- Jangan menaruh file `.env`, database lokal, atau data refleksi siswa ke GitHub.

### Pengembangan lokal

Secara default, `STORAGE_BACKEND` tidak diatur sehingga adapter menggunakan penyimpanan lokal `private_storage/`. Untuk menjalankan lokal, gunakan `python run.py` seperti bagian instalasi Windows di atas.
