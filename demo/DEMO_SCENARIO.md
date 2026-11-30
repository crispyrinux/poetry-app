# Skenario Demo 15 Menit — Ruang Puisi

Target: `http://54.159.29.182`
Basis kode: `poetry-app` commit `0d3e499`
Data: 5 akun dan 20 puisi dari `seed/` (jalankan `python seed/seed.py all` lebih dulu)

Demo ini **hanya memakai fitur yang benar-benar ada di server**. Tidak ada stop
container, k6, atau DLQ di dalam demo. Materi reliability tetap dipakai untuk laporan,
tetapi tidak ditampilkan sebagai bagian demo.

---

## 1. Apa yang didemokan

| Fitur | Bukti yang terlihat |
|---|---|
| Daftar dan login | Akun baru langsung masuk, token disimpan browser |
| Tulis puisi | Puisi tersimpan cepat, status analisis berubah sendiri |
| Explore | Tab Terbaru dan Populer memberi urutan berbeda |
| Detail puisi | Isi lengkap, penulis, tag, dan tema |
| Like | Angka apresiasi berubah dan tersimpan |
| Pencarian | Menemukan puisi berdasarkan kata dan tema |
| Edit | Analisis dijalankan ulang, tag/tema diperbarui |
| Puisi pribadi | Muncul di "Puisi saya", tidak di Explore/Pencarian |
| Profil | Bio bisa diubah, profil penulis lain bisa dibuka |
| Hapus | Puisi hilang dari Explore dan Pencarian |

Yang **tidak** diklaim: circuit breaker, read replica, dua replika API, readiness
check. Itu masuk slide batas sistem di menit 13:30.

---

## 2. Data yang tersedia

### Akun

| Username | Nama tampilan | Karya | Catatan |
|---|---|---|---|
| `demo_laras` | Laras Adiwidya | 4 (1 pribadi) | "Hujan di Pelabuhan" 4 like |
| `demo_bayu` | Bayu Prakoso | 4 (1 pribadi) | 2 like di "Langkah yang Tak Selesai" |
| `demo_sinta` | Sinta Maharani | 4 | 1 like di "Jam Tiga Pagi" |
| `demo_raka` | Raka Nurhadi | 4 | "Doa Sebelum Subuh" 3 like |
| `demo_nadia` | Nadia Kusuma | 4 | "Kota yang Tidak Tidur" 3 like |

Semua password: `RahasiaDemo123`.

### Puisi untuk dicari

| Kata kunci | Puisi yang muncul |
|---|---|
| `pelabuhan` | Hujan di Pelabuhan (Laras) |
| `subuh` | Doa Sebelum Subuh (Raka) |
| `kota` | Kota yang Tidak Tidur (Nadia), Lampu Kota Tengah Malam (data lama) |

### Puisi pribadi

| Puisi | Penulis |
|---|---|
| Bunga di Trotoar | demo_laras |
| Nisan di Halaman Belakang | demo_bayu |

---

## 3. Peran dan persiapan

| Peran | Tugas |
|---|---|
| Presenter | Sharescreen, klik, menjelaskan |
| Pencatat | Screenshot tiap adegan, isi tabel bukti |
| Operator data | Hanya jika perlu: jalankan `seed.py verify` sebelum mulai |

### Checklist 15 menit sebelum

- [ ] `python seed/seed.py verify` → `HASIL: SEMUA SESUAI`
- [ ] Buka website di **satu tab baru**, jangan pakai tab lama.
- [ ] Zoom browser 110–125% agar terbaca saat sharescreen.
- [ ] Notifikasi Windows dan chat dimatikan.
- [ ] Rekaman layar dimulai.
- [ ] Catatan kredensial terbuka di layar kedua (jangan di tab yang sama).
- [ ] Siapkan 3 username tamu: `demo_tamu_1130`, `demo_tamu_1130b`, `demo_tamu_1130c`.

### Peringatan penting

**Jangan menekan F5 lebih dari 3–4 kali per menit.** Setiap muat halaman memanggil
`/api/auth/refresh`, dan Nginx membatasi `/api/auth/` 5 request/menit. Kalau kena 429,
frontend menganggap session habis dan otomatis logout. Gunakan navigasi di dalam
aplikasi (klik menu), bukan refresh.

---

## 4. Timeline

| Menit | Adegan | Yang ditunjukkan |
|---|---|---|
| 0:00–1:00 | Pembuka | Arsitektur singkat, tujuan demo |
| 1:00–2:30 | Daftar akun baru + login | Akun kosong, siap menulis |
| 2:30–4:30 | Tulis puisi pertama | Status analisis async |
| 4:30–6:00 | Explore, detail, like, profil penulis | Read model feed dan like |
| 6:00–7:30 | Pencarian | Search index dari event |
| 7:30–9:15 | Edit + puisi pribadi | Analisis ulang, visibilitas |
| 9:15–10:45 | Profil sendiri | Edit bio lewat prompt |
| 10:45–12:15 | Hapus puisi | Tombstone, hilang dari feed/search |
| 12:15–13:30 | Penjelasan teknis | Kenapa semua tadi bisa jalan |
| 13:30–14:30 | Batas sistem | Yang belum diperbaiki |
| 14:30–15:00 | Penutup | Ringkasan + tanya jawab |

Kalau waktu mepet, potong adegan 9:15–10:45 (profil) dan sebutkan bahwa fitur itu
sudah diuji sebelumnya.

---

## 5. Detail adegan

### 5.1 Pembuka (0:00–1:00)

Satu slide, empat baris:

```text
Browser -> Nginx -> 6 API (FastAPI) -> MySQL / Redis
                          | outbox
                    RabbitMQ -> 9 worker -> feed, search, profil, like
```

Naskah:

> "Ruang Puisi memisahkan jalur tulis dan jalur baca. Saat pengguna memublikasikan
> puisi, API hanya menulis ke database dan outbox, lalu langsung membalas. Pekerjaan
> berat seperti ekstraksi keyword dan klasifikasi tema dikerjakan worker lewat
> RabbitMQ. Karena itu tombol Publikasikan terasa cepat, sementara tag dan tema
> muncul beberapa detik kemudian."

### 5.2 Daftar dan login (1:00–2:30)

1. Klik **Masuk** di kanan atas.
2. Di dialog, klik **Daftar**.
3. Isi:
   - **Nama tampilan**: `Tamu Undangan`
   - **Email**: kosongkan
   - **Username**: `demo_tamu_1130`
   - **Password**: `RahasiaDemo123`
4. Klik tombol **Daftar**.

Yang harus terlihat: dialog tertutup, nama `Tamu Undangan` muncul di kanan atas,
tombol **Keluar** aktif, dan notifikasi "Akun berhasil dibuat. Selamat datang!".

5. Klik **Puisi saya** → tampil keadaan kosong.

Naskah:

> "Registrasi hanya menulis satu baris di identity_db dan satu event
> `user.registered` ke outbox. Profil publik dibangun worker dari event itu, bukan
> ditulis langsung oleh API identitas."

Kalau username sudah dipakai (misalnya karena latihan), gunakan `demo_tamu_1130b`.
Kalau muncul error 429, tunggu 60 detik lalu ulangi.

### 5.3 Tulis puisi pertama (2:30–4:30)

1. Di **Puisi saya**, klik **+ Tulis puisi**.
2. Judul: `Catatan dari Kursi Terakhir`
3. Isi (tempel persis, mengandung kata kunci agar tag muncul):

```text
Hujan turun di kursi terakhir,
senja tinggal di ujung lorong.
Aku menulis nama yang tak kembali,
menyimpan rindu di halaman kosong.

Kota sudah pulang ke lampunya,
dan aku masih di sini.
Menunggu kabar yang tak pernah datang,
menulis surat yang tak pernah dikirim.
```

4. Visibilitas: **Publik**.
5. Klik **Publikasikan puisi**.

Yang harus terlihat:
- Kartu muncul dengan status **"Analisis diproses"**.
- Dalam 3–5 detik, klik **Puisi saya** lagi → status berubah **"Analisis selesai"**.
- Tag hasil YAKE muncul (misalnya memuat `hujan` atau `kursi`), dan tema **alam** /
  **kerinduan** muncul.

Naskah:

> "API membalas 201 sebelum analisis selesai. Dua worker berjalan paralel:
> auto-tagging memakai YAKE, dan theme extraction mencocokkan kata kunci tema.
> Status baru menjadi COMPLETED setelah keduanya selesai."

### 5.4 Explore, detail, like, profil penulis (4:30–6:00)

1. Klik **Explore**.
2. Tunjukkan tab **Terbaru** — puisi baru ada di paling atas.
3. Klik tab **Populer** — "Hujan di Pelabuhan" naik ke atas (4 like).
4. Klik judul **Hujan di Pelabuhan** → dialog detail terbuka: isi, penulis, tag, tema.
5. Tutup dialog.
6. Klik tombol like **♡ 4 apresiasi** pada kartu itu → berubah menjadi **♥ 5 apresiasi**.
7. Klik nama penulis **Laras Adiwidya @demo_laras** → halaman profil penulis.
8. Tunjukkan: 3 karya publik, puisi pribadinya tidak muncul.

Naskah:

> "Feed adalah read model terpisah. Like juga bukan UPDATE langsung ke tabel puisi:
> like service menulis like lalu mengirim event, dan projector memperbarui angka di
> feed_db. Karena itu angka like di feed bisa sedikit tertinggal dari like_db."

### 5.5 Pencarian (6:00–7:30)

1. Klik kotak pencarian di header, ketik `pelabuhan`, tekan Enter.
2. Hasil: **Hujan di Pelabuhan**.
3. Cari `subuh` → **Doa Sebelum Subuh**.
4. Cari `kota` → **Kota yang Tidak Tidur** dan beberapa puisi lama.

Naskah:

> "Pencarian tidak memakai LIKE ke poetry_db. search-indexer membangun dokumen
> pencarian dari event yang sama, termasuk keyword dan tema hasil analisis. Cache
> pencarian 20 detik, jadi hasil bisa terasa sedikit tertunda setelah puisi baru."

### 5.6 Edit dan puisi pribadi (7:30–9:15)

**Edit:**

1. Klik **Puisi saya**.
2. Pada kartu "Catatan dari Kursi Terakhir", klik **Edit**.
3. Ubah judul menjadi `Catatan dari Kursi Terakhir (Revisi)`.
4. Klik **Simpan perubahan**.
5. Notifikasi: "Puisi diperbarui. Analisis sedang dijalankan ulang."
6. Status kembali **"Analisis diproses"**, lalu **"Analisis selesai"**.

**Puisi pribadi:**

7. Klik **+ Tulis puisi** lagi.
8. Judul: `Surat yang Tidak Dikirim`
9. Isi:

```text
Surat ini tidak akan dikirim,
hanya disimpan di laci paling bawah.
Ada rindu yang lebih baik tinggal,
daripada pergi dan tidak kembali.
```

10. Visibilitas: **Pribadi** → **Publikasikan puisi**.
11. Puisi muncul di **Puisi saya**.
12. Klik **Explore**, lalu cari `dikirim` → puisi itu **tidak muncul**.

Naskah:

> "Visibilitas PRIVATE tetap disimpan dan dianalisis, tetapi projector feed dan
> search tidak memproyeksikannya ke ruang publik. Jadi satu database, dua ruang
> tampil yang berbeda."

### 5.7 Profil sendiri (9:15–10:45)

1. Klik **Profil saya**.
2. Klik **Edit profil**.
3. Muncul prompt **"Nama tampilan"** → ubah menjadi `Tamu Undangan` → **OK**.
4. Muncul prompt **"Bio singkat"** → ketik `Mencoba ruang puisi.` → **OK**.
5. Halaman profil memuat ulang, bio baru terlihat.

Catatan: ini memakai `window.prompt` bawaan browser, bukan modal aplikasi. Kalau
tidak sengaja klik Cancel, ulangi dari **Edit profil**.

Naskah:

> "Profil juga read model. Mengubah bio mengirim event `profile.updated`, dan
> projector memperbarui nama penulis di semua kartu puisi yang sudah ada."

### 5.8 Hapus puisi (10:45–12:15)

1. Klik **Puisi saya**.
2. Pada "Surat yang Tidak Dikirim", klik **Hapus**.
3. Browser menampilkan konfirmasi "Hapus puisi ini? Tindakan ini tidak dapat
   dibatalkan." → klik **OK**.
4. Notifikasi "Puisi berhasil dihapus."
5. Klik **Explore** → puisi tidak ada.
6. Cari `dikirim` → tidak ditemukan.

Naskah:

> "Hapus tidak benar-benar menghapus baris di semua service. poetry_db menandai
> puisi terhapus, lalu event `poem.deleted` menghapus proyeksi di feed, search, dan
> like. Tombstone mencegah event lama yang datang terlambat menghidupkan kembali
> puisi."

### 5.9 Penjelasan teknis (12:15–13:30)

Satu slide, lima poin:

1. **Transactional outbox** — event ditulis di transaksi yang sama dengan data.
2. **Worker terpisah** — auto-tagging, tema, feed, search, profil, like.
3. **Idempotent consumer** — `processed_events` mencegah pemrosesan ganda.
4. **Retry + DLQ** — gagal diproses ulang 2/5/15 detik, lalu masuk DLQ.
5. **Cache** — feed 25 detik, search 20 detik, dengan fallback ke database.

Kalimat penutup:

> "Semua yang tadi kalian lihat adalah efek dari alur ini. Tidak ada satu request
> pun yang menunggu analisis selesai."

### 5.10 Batas sistem (13:30–14:30)

Satu slide, jujur:

| Belum diperbaiki | Konsekuensi |
|---|---|
| MySQL satu instance, tanpa retry/circuit breaker | DB mati = 5xx |
| Nginx satu instance | Gateway mati = outage total |
| `/health` masih statis | Container "healthy" walau DB mati |
| RabbitMQ tanpa named volume | `docker compose down` menghapus queue |

Naskah:

> "Empat hal ini ada di rancangan laporan, tetapi belum diimplementasikan di kode.
> Kami memilih tidak mendemokannya sebagai keberhasilan."

### 5.11 Penutup (14:30–15:00)

Dua kolom:

**Terbukti di demo:** daftar/login, tulis puisi, analisis async, feed, like,
pencarian, edit, puisi pribadi, profil, hapus, dan konsistensi read model.

**Masih rancangan:** circuit breaker, retry DB, read replica, dua replika API,
readiness check, named volume RabbitMQ.

---

## 6. Kalau ada masalah

| Gejala | Penyebab | Tindakan |
|---|---|---|
| Tiba-tiba logout | F5 terlalu sering, `/api/auth/refresh` kena 429 | Tunggu 60 detik, login lagi |
| Register gagal "sudah digunakan" | Username sudah dipakai saat latihan | Pakai `demo_tamu_1130b` |
| Error 429 saat daftar | Batas 5 request auth/menit | Tunggu 60 detik, ulangi sekali |
| Status analisis tidak berubah >15 detik | Worker lambat/mati | Jangan debugging; lanjut, jelaskan sebagai keterlambatan |
| Pencarian kosong setelah tulis | Cache 20 detik / indexer belum jalan | Tunggu, ulangi sekali |
| Like tidak berubah | Proyeksi like tertinggal | Klik sekali lagi, atau refresh satu kali |
| Profil penulis 404 | Profil belum terproyeksi | Buka puisi lain, jangan tunggu |

Aturan: **satu masalah, satu percobaan, lalu lanjut.** Demo 15 menit tidak punya
ruang untuk debugging.

---

## 7. Bukti yang dikumpulkan

| No | Adegan | Bukti | Hasil |
|---|---|---|---|
| 1 | Daftar + login | Screenshot nama akun di header | |
| 2 | Tulis puisi | Screenshot status "Analisis diproses" | |
| 3 | Analisis selesai | Screenshot tag + tema muncul | |
| 4 | Explore | Screenshot tab Terbaru dan Populer | |
| 5 | Like | Screenshot angka sebelum dan sesudah | |
| 6 | Pencarian | Screenshot hasil `pelabuhan` dan `subuh` | |
| 7 | Edit | Screenshot status setelah edit | |
| 8 | Puisi pribadi | Screenshot ada di "Puisi saya", tidak ada di Explore | |
| 9 | Profil | Screenshot bio baru | |
| 10 | Hapus | Screenshot puisi hilang dari Explore | |

Simpan di `demo/evidence/` dengan nama `01-daftar.png`, `02-tulis.png`, dst.

---

## 8. Setelah demo

1. Hapus puisi tamu yang tersisa lewat **Puisi saya → Hapus**, supaya feed tidak
   makin penuh. Akun tamu tidak bisa dihapus lewat API.
2. Isi tabel bukti dan pindahkan ringkasannya ke laporan.
3. Kalau demo diulang, pakai username tamu berikutnya.
