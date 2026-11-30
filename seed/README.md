# Seed Data Demo

Membuat 5 akun dan 20 puisi di server demo, plus like, supaya setiap fitur di
skenario demo punya data yang bisa diklik.

Semua request lewat Nginx publik (`http://54.159.29.182`), sama seperti browser.
Tidak perlu `pip install`; hanya Python 3.9+.

## Isi folder

| File | Isi |
|---|---|
| `accounts.json` | 5 akun demo: username, nama tampilan, bio, email |
| `poems.json` | 20 puisi: judul, isi, visibility, penulis, target like |
| `seed.py` | Skrip seeding |
| `accounts.generated.json` | Dibuat otomatis: token dan `poem_id` (jangan di-commit) |

## Perintah

```bash
# buat akun, puisi, like, lalu verifikasi
python seed/seed.py all

# hanya verifikasi (aman dijalankan kapan saja)
python seed/seed.py verify

# lihat rencana tanpa menyentuh server
python seed/seed.py all --dry-run

# hapus puisi seed (akun tetap ada)
python seed/seed.py cleanup --yes
```

Opsi lain:

```bash
--base http://54.159.29.182   # target lain
--auth-delay 13               # jeda antar request auth (detik)
--wait 45                     # jeda sebelum like dan verifikasi
```

## Durasi

| Tahap | Perkiraan |
|---|---|
| 5 akun (10 request auth) | 2 menit, karena Nginx membatasi `/api/auth/` 5 request/menit |
| 20 puisi | 10–20 detik |
| Menunggu proyeksi event | 45 detik |
| Like + verifikasi | 15 detik |
| **Total** | **± 3 menit** |

Skrip otomatis memberi jeda 13 detik antar request auth. Kalau muncul 429, skrip
menunggu 15 detik lalu mengulang sendiri.

## Sifat idempotent

- Register balas `409` → skrip lanjut login, bukan berhenti.
- Judul puisi sudah ada di akun itu → dilewati.
- Like sudah ada → `POST /api/likes/{id}` mengembalikan `changed: false`, tidak dobel.
- Token disimpan di `accounts.generated.json` dan dipakai ulang sampai 25 menit.

Jadi `seed.py all` boleh dijalankan berkali-kali.

## Akun demo

| Username | Nama tampilan | Password |
|---|---|---|
| `demo_laras` | Laras Adiwidya | `RahasiaDemo123` |
| `demo_bayu` | Bayu Prakoso | `RahasiaDemo123` |
| `demo_sinta` | Sinta Maharani | `RahasiaDemo123` |
| `demo_raka` | Raka Nurhadi | `RahasiaDemo123` |
| `demo_nadia` | Nadia Kusuma | `RahasiaDemo123` |

Password ada di `accounts.json` (field `password`), bisa diganti sebelum run pertama.

## Puisi populer

Tiga puisi diberi like lebih banyak dari data lama (maksimal 2 like), supaya masuk
puncak tab **Populer**:

| Puisi | Like |
|---|---|
| Hujan di Pelabuhan | 4 |
| Doa Sebelum Subuh | 3 |
| Kota yang Tidak Tidur | 3 |

## Kalau verifikasi gagal

1. Tunggu 60 detik, lalu `python seed/seed.py verify` lagi. Feed cache 25 detik dan
   search cache 20 detik.
2. Cek `python seed/seed.py all` — kalau akun sudah ada tapi login gagal, berarti
   password di `accounts.json` berbeda dengan yang terdaftar. Ganti username atau
   password.
3. Kalau like gagal `404`, puisi belum terproyeksi ke `like_db`. Skrip mengulang
   otomatis 6 kali dengan jeda 10 detik.

## Catatan

- Data ini nyata di server. Akun tidak bisa dihapus lewat API; hanya puisinya.
- Jangan jalankan `cleanup` saat demo berlangsung.
