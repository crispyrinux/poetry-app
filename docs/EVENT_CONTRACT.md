# Event Contract — Social Poetry Platform

## Konvensi envelope

```json
{
  "event_id": "UUID unik untuk event",
  "event_type": "poem.created",
  "occurred_at": "2026-11-22T08:00:00+00:00",
  "correlation_id": "ID satu alur request bisnis",
  "trace_context": {"traceparent": "W3C trace context jika tersedia"},
  "data": {}
}
```

RabbitMQ exchange: `poetry.events` (type `topic`, durable). Publisher menggunakan persistent message dan publisher confirms.

## 1. `user.registered`

Publisher: Identity Service. Consumer: Profile projection.

```json
{
  "user_id": "UUID",
  "username": "penulis",
  "display_name": "Nama Penulis"
}
```

## 2. `profile.updated`

Publisher: Profile Service. Consumer: Feed projector.

```json
{
  "user_id": "UUID",
  "username": "penulis",
  "display_name": "Nama Penulis",
  "bio": "Bio singkat",
  "avatar_url": null,
  "updated_at": "2026-11-22T08:00:00"
}
```

## 3. `poem.created` dan `poem.updated`

Publisher: Poetry Command Service. Consumers: Auto-tagging, Theme Extraction, Feed projector, Search indexer.

```json
{
  "poem_id": "UUID",
  "poem_version": 1,
  "author_id": "UUID",
  "author_username": "penulis",
  "title": "Hujan di Ujung Senja",
  "content": "Isi puisi lengkap...",
  "visibility": "PUBLIC",
  "analysis_status": "PENDING",
  "created_at": "2026-11-22T08:00:00",
  "updated_at": "2026-11-22T08:00:00"
}
```

`poem_version` dimulai dari 1 dan dinaikkan setiap kali isi/judul/visibility diperbarui. Consumer harus mengabaikan hasil untuk versi yang lebih lama.

## 4. `poem.deleted`

Publisher: Poetry Command Service. Consumers: Auto-tagging, Theme Extraction, Feed, Search, Like projection untuk status visibilitas puisi publik.

```json
{
  "poem_id": "UUID",
  "author_id": "UUID",
  "poem_version": 2
}
```

Read model dan worker membuat tombstone supaya event terlambat tidak membuat puisi yang telah dihapus muncul kembali.

## 5. `poem.analyzed` — Auto-tagging

Publisher: Auto-tagging Service. Consumers: Feed, Search, Poetry status projector.

```json
{
  "poem_id": "UUID",
  "poem_version": 1,
  "analysis_type": "auto_tagging",
  "analysis_status": "completed",
  "algorithm": "YAKE",
  "language": "id",
  "tags": [
    {"keyword": "hujan", "score": 0.0123, "rank": 1},
    {"keyword": "senja", "score": 0.0241, "rank": 2}
  ],
  "poem_snapshot": {
    "author_id": "UUID",
    "author_username": "penulis",
    "title": "Hujan di Ujung Senja",
    "content": "Isi puisi lengkap...",
    "visibility": "PUBLIC",
    "created_at": "2026-11-22T08:00:00",
    "updated_at": "2026-11-22T08:00:00"
  }
}
```

Skor YAKE adalah ranking score, bukan probabilitas. Nilai lebih rendah menunjukkan kandidat yang lebih relevan menurut algoritma.

## 6. `poem.analyzed` — Theme Extraction

Publisher: Theme Extraction Service. Consumers: Feed, Search, Poetry status projector.

```json
{
  "poem_id": "UUID",
  "poem_version": 1,
  "analysis_type": "theme_extraction",
  "analysis_status": "completed",
  "algorithm": "dictionary-scoring-v1",
  "themes": [
    {"theme": "alam", "score": 4, "matched_terms": ["hujan", "langit", "senja"]}
  ],
  "poem_snapshot": {
    "author_id": "UUID",
    "author_username": "penulis",
    "title": "Hujan di Ujung Senja",
    "content": "Isi puisi lengkap...",
    "visibility": "PUBLIC",
    "created_at": "2026-11-22T08:00:00",
    "updated_at": "2026-11-22T08:00:00"
  }
}
```

`analysis_type` wajib dipakai agar event Auto-tagging dan Theme Extraction tidak saling menimpa. Poetry Command Service baru menandai `analysis_status=COMPLETED` setelah hasil `auto_tagging` dan `theme_extraction` untuk `poem_version` yang sama diterima; sebelum itu status tetap `PENDING` atau `PROCESSING`.

## 7. `like.created` dan `like.removed`

Publisher: Like Service. Consumer: Feed projector.

```json
{
  "poem_id": "UUID",
  "user_id": "UUID",
  "like_count": 12
}
```

Like harus unik untuk pasangan `(poem_id, user_id)`. Endpoint POST/DELETE idempotent.

## Like Service public-poem projection

Like Service menerima `poem.created`, `poem.updated`, dan `poem.deleted` ke queue sendiri. Proyeksi lokal `likeable_poems` menyimpan `poem_id`, `visibility`, dan `poem_version`, sehingga Like API dapat menolak Like untuk puisi yang tidak publik tanpa membaca database Poetry Service. Ketika puisi dihapus, relasi Like dibersihkan dan tombstone mencegah event lama menghidupkan kembali puisi.

## RabbitMQ queues dan binding

| Queue | Binding keys |
|---|---|
| `profile.events` | `user.registered` |
| `analysis.auto-tagging.events` | `poem.created`, `poem.updated`, `poem.deleted` |
| `analysis.theme-extraction.events` | `poem.created`, `poem.updated`, `poem.deleted` |
| `feed.projection.events` | `poem.created`, `poem.updated`, `poem.deleted`, `poem.analyzed`, `like.created`, `like.removed`, `profile.updated`, `user.registered` |
| `search.index.events` | `poem.created`, `poem.updated`, `poem.deleted`, `poem.analyzed` |
| `poetry.analysis-status.events` | `poem.analyzed` |
| `like.poem-projection.events` | `poem.created`, `poem.updated`, `poem.deleted` |

Setiap queue mempunyai retry queue dan DLQ sendiri. Pesan retry kembali hanya ke consumer asal.
