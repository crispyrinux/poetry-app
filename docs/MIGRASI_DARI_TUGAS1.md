# Migrasi dari Tugas 1 ke Social Poetry Platform

## 1. Komponen Tugas 1 yang dipertahankan

Repository saat ini berisi aplikasi PHP monolitik dengan `server.php`, `database/schema.sql`, frontend `index.html`, serta Lambda/Jimp dan asset template. Paket microservices ini tidak menghapus file-file tersebut.

| Komponen lama | Perlakuan pada MVP baru |
|---|---|
| `server.php` | Dipertahankan sebagai implementasi lama/referensi; tidak dijalankan oleh stack microservices |
| `database/schema.sql` | Dipertahankan; database baru dibuat oleh `infra/mysql/init/01-databases.sql` |
| `index.html` root | Dipertahankan; Nginx baru menyajikan `frontend/index.html` |
| `lambda/` | Dipertahankan; source image generation lama tetap tersedia |
| `latar1.jpeg`–`latar4.jpeg` | Dipertahankan pada repository lama |
| S3 / CloudFront / Lambda AWS | Dapat tetap digunakan untuk hosting frontend dan media, lihat `AWS_DEPLOYMENT.md` |

## 2. Mengapa tidak memakai langsung database lama?

Database lama dibuat untuk monolitik dan memiliki tabel `users` serta `puisi` dengan numeric ID dan relasi foreign key lintas tabel. Arsitektur baru menggunakan UUID dan database owner per service. Jika service baru langsung mengakses tabel lama, ketergantungan monolitik akan tetap terbawa.

Karena itu database baru dibuat terpisah:
- Identity DB menyimpan account dan refresh-token.
- Poetry DB menyimpan puisi canonical.
- Analysis/Theme DB menyimpan hasil masing-masing processor.
- Feed/Search DB menyimpan read model.
- Like DB menyimpan relasi like.

## 3. Apakah akun lama otomatis bisa dipakai?

Belum. Password lama dibuat oleh PHP `password_hash()` dan schema/ID lama berbeda. MVP baru menggunakan Argon2 untuk password baru. Pengguna perlu registrasi ulang pada platform baru, kecuali kelompok membuat migrasi terencana yang memetakan ID lama ke UUID baru dan menangani verifikasi hash lama secara aman.

Jangan menyalin `password` hash lama ke kolom `password_hash` tanpa pemeriksaan algoritma dan rencana migrasi yang benar.

## 4. Apakah puisi lama dipindahkan?

Tidak ada import otomatis di paket MVP ini. Jika data lama perlu dipertahankan:

1. Backup database lama dan object S3 terlebih dahulu.
2. Buat mapping `old_user_id -> new_user_uuid`.
3. Buat UUID baru untuk setiap puisi.
4. Import puisi ke Poetry DB dengan visibility yang disepakati (jangan otomatis membuat data privat menjadi publik).
5. Publikasikan event `poem.created` melalui outbox, atau jalankan reindex/backfill terkontrol untuk Feed, Search, Auto-tagging, dan Theme.
6. Validasi jumlah data dan pemiliknya sebelum membuka aplikasi ke pengguna.

Untuk demo kuliah, lebih aman mulai dengan akun dan puisi baru apabila migrasi historis tidak diminta dosen.

## 5. Media image generation lama

Lambda/Jimp dan S3 tidak dihapus. Namun UI microservices MVP saat ini memprioritaskan empat bagian tim (Auto-tagging, Theme Extraction, Public Feed, Search) beserta auth, CRUD, profile, dan like. Endpoint media lama belum dihubungkan ke Poetry Command Service baru.

Jika kelompok ingin mempertahankan fitur kartu puisi bergambar, buat Media Service adapter yang memanggil Lambda Function URL dan menyimpan object S3, kemudian tambahkan metadata `image_key` pada Poetry Service. Jangan memindahkan credential AWS ke frontend atau mengubah Lambda lama menjadi bagian dari service NLP.
