# API Endpoints

Semua endpoint diakses melalui Nginx pada `http://localhost:8080`.

## Identity

| Method | Path | Auth | Keterangan |
|---|---|---|---|
| POST | `/api/auth/register` | Tidak | Buat akun |
| POST | `/api/auth/login` | Tidak | Login, access JWT + refresh cookie HttpOnly |
| POST | `/api/auth/refresh` | Refresh cookie | Rotasi refresh token dan terbitkan access token baru |
| POST | `/api/auth/logout` | Refresh cookie opsional | Cabut refresh token dan hapus cookie |
| GET | `/api/auth/me` | Bearer JWT | Informasi akun dari token |

Register body:

```json
{
  "username": "penulis01",
  "password": "password-minimal-8",
  "email": "penulis@example.com",
  "display_name": "Penulis Puisi"
}
```

Login body:

```json
{"username": "penulis01", "password": "password-minimal-8"}
```

## Profile

| Method | Path | Auth | Keterangan |
|---|---|---|---|
| GET | `/api/profiles/{user_id}` | Tidak | Profil publik |
| GET | `/api/profiles/me` | Bearer JWT | Profil sendiri |
| PATCH | `/api/profiles/me` | Bearer JWT | Edit nama tampilan, bio, avatar URL |

## Poetry Command

| Method | Path | Auth | Keterangan |
|---|---|---|---|
| POST | `/api/poems` | Bearer JWT | Membuat puisi dan outbox event |
| GET | `/api/poems/mine?limit=50` | Bearer JWT | Histori semua puisi sendiri, termasuk private |
| GET | `/api/poems/{poem_id}` | Bearer JWT + owner | Detail puisi sendiri |
| PUT | `/api/poems/{poem_id}` | Bearer JWT + owner | Edit puisi dan naikkan version |
| DELETE | `/api/poems/{poem_id}` | Bearer JWT + owner | Hapus puisi dan terbitkan event |

Create/update body:

```json
{
  "title": "Hujan di Ujung Senja",
  "content": "Isi puisi lengkap...",
  "visibility": "PUBLIC"
}
```

Visibility dapat bernilai `PUBLIC` atau `PRIVATE`.

## Feed / Explore

| Method | Path | Auth | Keterangan |
|---|---|---|---|
| GET | `/api/feed?sort=latest&limit=20` | Tidak | Global feed terbaru |
| GET | `/api/feed?sort=popular&limit=20` | Tidak | Top popular, satu halaman |
| GET | `/api/feed/users/{user_id}/poems?limit=30` | Tidak | Histori karya publik penulis |
| GET | `/api/feed/poems/{poem_id}` | Tidak | Detail puisi publik |

Latest feed memakai `cursor` dari response untuk halaman berikutnya:

```json
{"items": [], "next_cursor": "...", "has_more": true}
```

## Search

| Method | Path | Auth | Keterangan |
|---|---|---|---|
| GET | `/api/search?q=hujan&limit=20` | Tidak | Cari judul, isi, tag, tema |

Query min 2 karakter dan max 80 karakter. Search hanya mengembalikan puisi publik.

## Like

| Method | Path | Auth | Keterangan |
|---|---|---|---|
| POST | `/api/likes/{poem_id}` | Bearer JWT | Like puisi (idempotent) |
| DELETE | `/api/likes/{poem_id}` | Bearer JWT | Unlike puisi (idempotent) |
| GET | `/api/likes/status?poem_ids=id1,id2` | Bearer JWT | Status like batch untuk puisi publik, maksimal 50 ID |
| GET | `/api/likes/{poem_id}/status` | Bearer JWT | Status like satu puisi publik; puisi privat/tidak ditemukan menghasilkan 404 |

## Health dan observability

Setiap API memiliki `/health` dan `/metrics` di jaringan internal. Metrics worker diekspos oleh Prometheus client pada port internal masing-masing container. Frontend tidak perlu mengakses endpoint metrics.
