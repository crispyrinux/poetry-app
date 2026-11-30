# Rencana Pengujian, Scalability, dan SLO

Dokumen ini memisahkan target rancangan dari hasil pengukuran. Angka SLO di bawah adalah target awal untuk demonstrasi kelompok, bukan SLA komersial. Catat hasil aktual dari pengujian laptop/lingkungan deployment sebelum menyatakan target tercapai.

## 1. SLI dan SLO MVP

| SLI | Target SLO awal | Cara ukur |
|---|---|---|
| Availability API inti | ≥ 99,5% selama sesi uji 1 jam | Request sukses / seluruh request ke endpoint health dan API uji |
| Feed latency | p95 < 500 ms pada dataset uji 1.000 puisi | Histogram `http_request_duration_seconds` untuk route Feed |
| Search latency | p95 < 500 ms pada dataset uji 1.000 puisi | Histogram durasi route Search |
| Submit latency | p95 < 500 ms untuk penyimpanan awal | `POST /api/poems`; tidak menunggu analisis |
| Auto-tagging completion | p95 < 30 detik untuk puisi < 12.000 karakter pada beban uji | `event_processing_duration_seconds` dan selisih waktu event submit/hasil |
| Theme completion | p95 < 30 detik pada beban uji yang sama | Metrik worker Theme dan status puisi |
| API error rate | < 1% pada beban normal uji | HTTP 5xx / seluruh request; pisahkan 4xx validasi |
| Event processing error | < 1% setelah retry, DLQ diperiksa | `event_processing_errors_total` dan jumlah DLQ |

SLO harus disertai jendela waktu, populasi request, dan metode ukur. SLO yang tidak diukur bukan bukti bahwa sistem sudah memenuhi target.

## 2. Functional end-to-end

1. Register akun A, login, dan pastikan refresh token diterbitkan sebagai cookie HttpOnly.
2. Buat puisi dengan visibility PUBLIC. Response submit harus mengonfirmasi puisi tersimpan tanpa menunggu NLP selesai.
3. Pastikan `poem.created` masuk ke antrean Auto-tagging, Theme, Feed, dan Search yang masing-masing berbeda.
4. Pastikan Auto-tagging dan Theme memproses event dan menerbitkan `poem.analyzed` dengan `analysis_type` berbeda.
5. Pastikan status puisi menjadi COMPLETED hanya setelah kedua hasil analisis untuk `poem_version` yang sama selesai.
6. Pastikan puisi muncul di Global Feed dan dapat ditemukan melalui judul, isi, tag, serta tema.
7. Buka profil penulis dan pastikan riwayat hanya berisi puisi PUBLIC.
8. Login akun B, berikan Like; ulangi request Like dan pastikan count tidak bertambah dua kali.
9. Edit puisi dan pastikan versi naik, hasil analisis lama dibersihkan, feed/search diperbarui.
10. Ubah visibility menjadi PRIVATE dan pastikan puisi tidak lagi muncul di feed, profil publik, atau Search.
11. Hapus puisi dan pastikan Feed, Search, serta relasi Like dibersihkan melalui event. Like terhadap puisi PRIVATE atau tidak dikenal harus ditolak.

## 3. Reliability dan failure test

### Worker mati sementara

1. Jalankan `docker compose stop auto-tagging-worker`.
2. Terbitkan beberapa puisi.
3. Pastikan puisi tetap tersimpan dan dapat ditampilkan dengan status PENDING/PROCESSING.
4. Jalankan `docker compose up -d auto-tagging-worker`.
5. Pastikan antrean diproses setelah worker hidup kembali.

### Retry dan DLQ

Gunakan event test yang sengaja membuat handler gagal (jangan mengubah data produksi). Pastikan pesan masuk retry queue bertingkat dan akhirnya DLQ setelah batas retry. Periksa RabbitMQ Management UI.

### Idempotency

Terbitkan event yang sama dua kali dengan `event_id` yang sama. Pastikan `ProcessedEvent` mencegah pemrosesan ganda. Ulangi event dengan `poem_version` yang lebih lama dan pastikan hasil terbaru tidak tertimpa.

### Cache fallback

Hentikan Redis sementara. Feed/Search/Profile harus tetap membaca database dan tidak mengembalikan HTTP 500 hanya karena cache gagal. Setelah Redis kembali, cache dapat terisi lagi.

### Late event setelah delete

Hapus puisi, lalu kirim event `poem.analyzed` versi lama. Tombstone harus mencegah puisi muncul kembali di Feed atau Search.

## 4. Scaling test

Scale worker terpisah karena worker adalah competing consumers pada queue masing-masing:

```powershell
docker compose up -d --scale auto-tagging-worker=3
docker compose up -d --scale theme-worker=3
```

Bandingkan jumlah pesan selesai per menit dan queue depth saat satu worker dan tiga worker berjalan. Jangan hanya membandingkan jumlah container.

API dapat direplikasi secara terpisah melalui Nginx upstream DNS resolution:

```powershell
docker compose up -d --scale feed-api=2
docker compose up -d --scale search-api=2
```

Pastikan request berhasil diarahkan ke semua replica dan periksa log masing-masing container. Satu Nginx + Compose pada satu laptop tetap satu host; ini bukan High Availability lintas host/AZ.

## 5. Observability yang diperiksa

- Prometheus: `http://localhost:9090`
- Grafana: `http://localhost:3000`
- Jaeger: `http://localhost:16686`
- RabbitMQ Management: `http://localhost:15672`

Metrics penting: `http_requests_total`, `http_request_duration_seconds`, `events_processed_total`, `event_processing_errors_total`, `event_processing_duration_seconds`, dan `cache_operations_total`. Queue depth/ready/unacked dilihat melalui RabbitMQ Management atau Prometheus plugin.

## 6. Batas klaim High Availability

Docker Compose yang berjalan pada satu laptop atau satu VM hanya membuktikan pemisahan proses, restart policy, dan kemampuan menambah replica pada satu host. Jika host, satu MySQL container, RabbitMQ container, atau Nginx tunggal mati, beberapa fungsi masih dapat terganggu. Untuk HA produksi, gunakan beberapa host/AZ, load balancer redundan, broker cluster, database replication/failover, Redis failover, secret manager, backup/restore drill, dan uji failover.
