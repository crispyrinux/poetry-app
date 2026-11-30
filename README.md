# Ruang Puisi — Social Poetry Platform

Platform publikasi puisi dengan arsitektur **microservices + event-driven**. Backend memisahkan jalur transaksi HTTP (FastAPI) dari pemrosesan latar belakang (auto-tagging, ekstraksi tema, proyeksi feed, indexing pencarian) melalui RabbitMQ.

**Deployment aktif:** <http://54.159.29.182/> (HTTP, tanpa domain/TLS)

## Komponen

| Lapisan | Komponen |
|---|---|
| Gateway | Nginx — menyajikan frontend statis dan meneruskan `/api/*` |
| API | `identity-api`, `profile-api`, `poetry-api`, `feed-api`, `search-api`, `like-api` |
| Worker | `auto-tagging-worker`, `theme-worker`, `feed-projector`, `search-indexer`, `profile-consumer`, `poetry-status-projector`, `like-poem-projector` |
| Outbox publisher | 6 proses, satu per service yang menerbitkan event |
| Broker | RabbitMQ — topic exchange `poetry.events`, retry bertingkat, DLQ per queue |
| Cache | Redis — cache-aside untuk feed, search, profil |
| Data | MySQL 8.4 — 8 schema terpisah per service |
| Observability | Prometheus, Grafana, Jaeger (OTLP) |

Rincian kontrak API dan event ada di [`docs/`](docs/).

## Menjalankan lokal

Prasyarat: Docker Desktop (Compose v2) dengan RAM minimal 8 GB.

```bash
cp .env.example .env      # opsional untuk lokal; wajib untuk deploy
docker compose up -d --build
```

Buka <http://localhost:8080>. Untuk melihat log:

```bash
docker compose ps
docker compose logs -f nginx
```

## Deploy ke VM

Konfigurasi bawaan hanya mem-publish gateway ke `127.0.0.1:8080`. Untuk server, gunakan override produksi:

```bash
cp deploy/.env.production.example .env
nano .env                 # isi seluruh nilai CHANGE_ME
docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml up -d --build
```

Langkah lengkap (EC2/VPS, security group, backup, verifikasi) ada di [`deploy/README.md`](deploy/README.md).

## Konfigurasi environment

| Variabel | Wajib diganti saat deploy | Keterangan |
|---|---|---|
| `MYSQL_ROOT_PASSWORD` | ya | Hanya diterapkan saat volume MySQL pertama kali dibuat |
| `JWT_SECRET` | ya | Buat dengan `openssl rand -hex 32` |
| `RABBITMQ_DEFAULT_USER` / `RABBITMQ_DEFAULT_PASS` | ya | Ikut membentuk `RABBITMQ_URL` |
| `GRAFANA_PASSWORD` | ya | Default `admin_change_me` |
| `COOKIE_SECURE` | sesuaikan | `true` hanya jika sudah HTTPS |
| `JWT_ISSUER`, `JWT_AUDIENCE`, `JWT_ACCESS_MINUTES`, `REDIS_URL`, `AUTO_TAG_LIMIT`, `EVENT_MAX_RETRIES`, `RABBITMQ_PREFETCH`, `LOG_LEVEL`, `OTEL_*` | tidak | Aman memakai default |

`.env` sudah di-ignore oleh Git. Jangan pernah commit file itu.

## Pengujian

```bash
pip install -r requirements-dev.txt
pytest
```

Smoke test terhadap stack yang berjalan:

```bash
bash deploy/smoke-test.sh http://localhost:8080
```

## Demo dan pengujian

| Folder | Isi |
|---|---|
| [`seed/`](seed/README.md) | Data demo: 5 akun, 20 puisi, dan like |
| [`demo/`](demo/DEMO_SCENARIO.md) | Skenario demo 15 menit dan checklist bukti |
| [`loadtest/`](loadtest/README.md) | Skenario k6: smoke, stress, spike, rate limit, write-async |
| [`loadtest/RESULTS.md`](loadtest/RESULTS.md) | Ringkasan hasil dan temuan |
| [`loadtest/server-handoff/`](loadtest/server-handoff/README.md) | Tugas failover untuk pemegang server |

## Batasan yang diketahui

Ini penting agar tidak terjadi klaim berlebih saat presentasi:

- Setiap API dan worker berjalan **satu instance** (belum ada replika Active-Active).
- Endpoint `/health` masih **statis** dan tidak memeriksa database/cache/broker.
- **Belum ada Circuit Breaker** maupun runtime retry database.
- **Belum ada Read Replica**; seluruh operasi baca dan tulis menuju satu primary.
- MySQL berjalan sebagai **satu container** untuk 8 schema — shared failure domain.
- RabbitMQ **belum memakai named volume**, sehingga queue dan isi DLQ hilang jika container dibuat ulang.
- Prometheus belum memiliki **alert rules** dan Alertmanager.
- Laporan `docs/Laporan_Reliability_dan_Failover_Grup_A.docx` memuat **rancangan** perbaikan reliability; sebagian belum diimplementasikan pada kode.

## Dokumentasi

| Dokumen | Isi |
|---|---|
| [`docs/ARSITEKTUR_DAN_INTEGRASI.md`](docs/ARSITEKTUR_DAN_INTEGRASI.md) | Arsitektur, batas service, alur sinkron/asinkron |
| [`docs/EVENT_CONTRACT.md`](docs/EVENT_CONTRACT.md) | Envelope dan payload event |
| [`docs/API_ENDPOINTS.md`](docs/API_ENDPOINTS.md) | Daftar endpoint |
| [`docs/TEST_PLAN_SLO.md`](docs/TEST_PLAN_SLO.md) | SLI/SLO dan skenario uji |
| [`docs/MIGRASI_DARI_TUGAS1.md`](docs/MIGRASI_DARI_TUGAS1.md) | Hubungan dengan aplikasi monolitik Tugas 1 |
| [`docs/AWS_DEPLOYMENT.md`](docs/AWS_DEPLOYMENT.md) | Opsi deployment AWS |
| [`docs/RELIABILITY_DAN_FAILOVER.pdf`](docs/RELIABILITY_DAN_FAILOVER.pdf) | Audit reliability dan rancangan failover |
| [`docs/Laporan_Reliability_dan_Failover_Grup_A.docx`](docs/Laporan_Reliability_dan_Failover_Grup_A.docx) | Laporan tugas |
| [`docs/Rancangan_Arsitektur_Kelompok_A_Scalable.md`](docs/Rancangan_Arsitektur_Kelompok_A_Scalable.md) | Dokumen rancangan arsitektur kelompok |
