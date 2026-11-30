# Laporan Reliability dan Failover

**Social Poetry Platform — Kelompok A**
PACS262521 Pengembangan Perangkat Lunak Scalable

Kenji Ratanaputra · Hammam Muhammad Yazid · Rafael Mahardika Arya D · Diayu Nur Aini

Basis implementasi yang diaudit: paket `Hasil Rafael` (microservices Python/FastAPI, RabbitMQ, Redis, MySQL, Nginx).
Dokumen rancangan yang dirujuk: [`ARSITEKTUR_DAN_INTEGRASI.md`](ARSITEKTUR_DAN_INTEGRASI.md), [`EVENT_CONTRACT.md`](EVENT_CONTRACT.md), [`TEST_PLAN_SLO.md`](TEST_PLAN_SLO.md).

Pemetaan ke format laporan yang diminta:

| Format tugas | Bagian dokumen ini |
|---|---|
| 1. Tabel Analisis Risiko | [Bagian 3](#3-tabel-analisis-risiko) |
| 2. Diagram Arsitektur yang Diperbaiki | [Bagian 4](#4-diagram-arsitektur-yang-diperbaiki) |
| 3. Rincian Solusi Teknis | [Bagian 5](#5-rincian-solusi-teknis) |
| Pendukung: metode, rencana verifikasi, SLO, batasan | Bagian 1, 2, 6, 7, 8, 9 |

---

## 1. Ruang Lingkup dan Metode Audit

Audit dilakukan dengan **penelusuran statis** terhadap kode, konfigurasi container, konfigurasi Nginx, skema inisialisasi database, dan konfigurasi observability. Setiap temuan pada laporan ini disertai rujukan `file:line` agar dapat diverifikasi ulang.

Batasan penting yang harus dibaca sebelum menilai laporan ini:

| Aspek | Status |
|---|---|
| Stack `docker compose up` | **Belum pernah dijalankan** pada lingkungan kelompok |
| Sifat temuan | Analisis statis (bukan hasil pengukuran runtime) |
| Angka latency/throughput | Berasal dari konfigurasi yang tertulis, bukan hasil uji beban |
| Angka SLO | Target rancangan dari `TEST_PLAN_SLO.md`, belum terukur |

Konsekuensinya, laporan ini **tidak mengklaim** ada atau tidaknya kegagalan berdasarkan observasi. Yang diklaim adalah: *berdasarkan konfigurasi saat ini, bila komponen X gagal dengan cara Y, maka perilaku sistem adalah Z.* Rencana pembuktian ada di Bagian 6.

Tiga titik kritis yang dipilih (sesuai cakupan tugas):

- **R1 — Data Layer:** ketersediaan MySQL ketika primary mati.
- **R2 — Synchronous Communication Path:** rantai Nginx → API → MySQL saat salah satu komponen melambat.
- **R3 — Asynchronous & Broker Path:** perilaku worker/broker saat crash di tengah pemrosesan.

---

## 2. Ringkasan Eksekutif

Temuan utama: **sistem sudah memiliki fondasi reliability yang lebih baik dari yang terlihat, tetapi fondasi itu belum dilengkapi lapisan pemulihan otomatis.**

Yang **sudah** benar dan tidak perlu dibangun ulang:

- Transactional outbox dengan `SELECT ... FOR UPDATE SKIP LOCKED` (`common/poetry_common/outbox.py:37-44`).
- Publisher confirms dan persistent message (`common/poetry_common/events.py:50-66`).
- Idempotent consumer lewat `ProcessedEvent` dalam transaksi yang sama dengan proyeksi (`services/feed_service/app/projector.py:29-30`).
- Retry bertingkat 2/5/15 detik + DLQ per queue, tanpa fan-out balik ke consumer lain (`common/poetry_common/events.py:95-114`).
- Manual acknowledgement dan `prefetch_count` (`common/poetry_common/events.py:129,146`).
- Tombstone untuk mencegah event terlambat menghidupkan puisi yang sudah dihapus (`services/feed_service/app/projector.py:34-37`).
- Cache bersifat best-effort: Redis mati tidak membuat read endpoint 500 (`common/poetry_common/cache.py:29-32`).

Yang **belum** ada dan menjadi inti perbaikan:

| # | Gap | Dampak |
|---|---|---|
| 1 | Tidak ada replika database, backup, maupun PITR | Primary mati = seluruh sistem berhenti; tidak ada RPO/RTO |
| 2 | `/health` mengembalikan `ok` statis, tidak memeriksa DB/Redis/broker | Load balancer/orkestrator mengira instance sehat padahal tidak bisa melayani |
| 3 | Tidak ada circuit breaker, retry DB, atau statement timeout | Query lambat menahan koneksi sampai Nginx memutus di 15 detik |
| 4 | RabbitMQ tanpa named volume | Queue dan **isi DLQ hilang** saat container dibuat ulang |
| 5 | Outbox publisher tidak punya batas percobaan per event | Satu event bermasalah memblokir seluruh event di belakangnya (head-of-line blocking) |
| 6 | DLQ tidak dimonitor dan tidak ada alat replay | Pesan gagal hilang dari pandangan operasional |
| 7 | Prometheus tanpa alerting rules, tanpa Alertmanager | Tidak ada notifikasi otomatis saat SLO dilanggar |

Poin 5 adalah temuan paling serius yang mudah terlewat, dan dibahas di Bagian 5.3.

---

## 3. Tabel Analisis Risiko

Kolom **Mitigasi Eksisting** memisahkan apa yang sudah dibangun dari apa yang masih gap. Severity dinilai dari kombinasi dampak pengguna dan kesulitan pemulihan.

| ID | Titik Kritis | Komponen / Bukti | Mode Kegagalan | Dampak terhadap Availability | Mitigasi Eksisting | Gap | Severity |
|---|---|---|---|---|---|---|---|
| **R1.1** | Primary database mati | `docker-compose.yml:28-41` (satu container `mysql:8.4`), `infra/mysql/init/01-databases.sql:1-8` (8 schema) | Container MySQL crash, host kehabisan disk, atau OOM | **Total outage.** 6 API dan 7 worker kehilangan datastore. Registrasi, login, publikasi, feed, search, like semuanya gagal. | `restart: unless-stopped`, healthcheck `mysqladmin ping`, `wait_for_database` saat start (`db.py:38-48`) | Tidak ada replika, backup terjadwal, PITR, maupun prosedur failover. Restart hanya memulihkan proses, bukan data yang hilang. | **Kritis** |
| **R1.2** | Shared failure domain 8 schema | `infra/mysql/init/01-databases.sql:1-8` | Satu container menampung seluruh database service | Kegagalan satu container menjatuhkan **semua** domain bisnis sekaligus. Isolasi database-per-service hanya logis, bukan fisik. | Pemisahan database, user, dan grant per service | Tidak ada pemisahan instance/cluster untuk domain yang beban kritikal | **Tinggi** |
| **R1.3** | Readiness probe tidak memeriksa dependensi | `/health` statis di `identity_service/app/main.py:66-68`, `poetry_service/app/main.py:63-65`, `feed_service/app/main.py:70-72`, `search_service/app/main.py:51-53`, `like_service/app/main.py:56-58` | DB atau Redis mati, tetapi `/health` tetap `200 ok` | Load balancer tetap mengirim trafik ke instance yang tidak bisa melayani → error 500 bagi pengguna, bukan pengalihan ke replika sehat | Endpoint `/health` tersedia dan dipakai `healthcheck` di Compose (`docker-compose.yml:89-94`) | Health check tidak membedakan *liveness* dan *readiness*, dan tidak menyentuh dependensi | **Tinggi** |
| **R1.4** | Budget koneksi melebihi kapasitas server | `db.py:24-31` (`pool_size=5`, `max_overflow=10` → 15/proses); `docker-compose.yml` 6 API + 7 worker + 6 outbox publisher | Lonjakan trafik memicu perluasan pool di banyak proses bersamaan | MySQL menolak koneksi (`Too many connections`), yang **merambat ke semua service** — bukan hanya service yang sibuk | `pool_pre_ping=True`, `pool_recycle=1800` | 25 proses × 15 = **375 koneksi potensial** vs `max_connections` default MySQL 8.4 = **151**. Tanpa `max_connections` eksplisit, tanpa connection pooler. | **Tinggi** |
| **R2.1** | Tidak ada circuit breaker | Tidak ditemukan implementasi CB di seluruh `services/` dan `common/` (pencarian `httpx`/`requests` tidak menemukan pemanggilan HTTP antar-service) | DB melambat, setiap request menunggu hingga timeout | Antrean request menumpuk; Nginx memutus di `proxy_read_timeout 15s` (`infra/nginx/default.conf:67`), pengguna melihat 504, sementara worker tetap menahan koneksi | Timeout Nginx `connect 3s` / `read 15s` | Tidak ada status Open untuk berhenti memanggil dependensi yang sedang sakit; tidak ada fallback terdefinisi | **Tinggi** |
| **R2.2** | Endpoint `async def` menjalankan I/O blocking | `poetry_service/app/main.py:68,87,97,106,128`; `like_service/app/main.py:65,102,131,150` — semua `async def` tetapi memakai SQLAlchemy sinkron | Satu query lambat memblokir event loop Uvicorn | **Bukan hanya request lambat:** seluruh request lain pada worker yang sama ikut tertahan, termasuk yang tidak menyentuh DB. Throughput satu replika turun mendekati nol. | Uvicorn multi-worker dapat ditambahkan | Tidak ada `run_in_threadpool`, tidak ada pemisahan endpoint sync/async, tidak ada bulkhead | **Tinggi** |
| **R2.3** | Tidak ada statement timeout / batas query | `db.py:24-31` tidak menetapkan `connect_args` timeout; `search_service/app/main.py:64-75` memakai `LIKE '%...%'` tanpa index | Query pemindaian penuh pada tabel yang membesar | Waktu respons naik linear terhadap jumlah puisi; cache miss menjadi mahal dan menyerap koneksi | Redis cache TTL 20 detik (`search_service/app/main.py:90`) meredam sebagian | Tanpa timeout, query "abu-abu" (tidak mati, tidak selesai) adalah penyebab utama thread/koneksi habis | **Sedang** |
| **R2.4** | Invalidasi cache global pada setiap event | `feed_service/app/projector.py:162` (`cache_delete_pattern(redis_client, "feed:*")`) | Setiap like atau perubahan profil menghapus **seluruh** cache feed | Cache stampede: seluruh request berikutnya menjadi cache miss dan menghantam DB bersamaan | TTL pendek 25 detik sebagai jaring pengaman | Invalidasi berbasis pola terlalu kasar; tidak ada single-flight/lock saat pengisian ulang | **Sedang** |
| **R3.1** | RabbitMQ tanpa persistensi | `docker-compose.yml:43-58` — service `rabbitmq` tidak memiliki `volumes:` | Container dibuat ulang (`docker compose up --force-recreate`, upgrade image, atau `down`) | Definisi queue, pesan yang belum diproses, dan **seluruh isi DLQ hilang**. Pesan yang sudah di-ack hilang dari outbox tetapi belum diproyeksikan → data read model tidak konsisten permanen. | `durable=True` pada exchange dan queue (`events.py:78-88`), `delivery_mode=2` | Durabilitas RabbitMQ disimpan di filesystem container; tanpa volume, deklarasi `durable` tidak menolong | **Kritis** |
| **R3.2** | Outbox publisher tanpa batas percobaan | `outbox.py:37-44` memilih **satu** baris tertua; `outbox.py:52-55` hanya menaikkan `attempts` tanpa ambang | Satu event tidak pernah bisa terbit (payload ditolak broker, ukuran melebihi `max_message_size`, routing key salah) | **Head-of-line blocking:** baris tertua selalu dipilih ulang, sehingga semua event yang lebih baru tidak pernah terkirim. Sistem tampak hidup, tetapi feed/search berhenti diperbarui tanpa error yang terlihat. | Kolom `attempts` dan `last_error` sudah dicatat | Tidak ada ambang maksimum, tidak ada pemindahan ke "outbox gagal", tidak ada metrik `outbox_pending`/`outbox_attempts` | **Kritis** |
| **R3.3** | DLQ tidak dimonitor | `events.py:112-114` mendeklarasikan DLQ; `infra/prometheus/prometheus.yml` tidak punya `rule_files`; dashboard `infra/grafana/dashboards/social-poetry-overview.json` hanya memuat `rabbitmq_queue_messages_ready` (panel 6) | Pesan gagal menumpuk di DLQ | Kegagalan pemrosesan menjadi **tidak terlihat**. Puisi tetap `PENDING` selamanya tanpa alarm; tim baru tahu dari keluhan pengguna. | Metrik `rabbitmq_queue_messages_ready` tersedia dari plugin `rabbitmq_prometheus` | Tidak ada panel/alert DLQ, tidak ada ambang, tidak ada Alertmanager, tidak ada prosedur replay | **Tinggi** |
| **R3.4** | Worker tanpa healthcheck | `docker-compose.yml:188-235,254-265,284-295,314-325` — worker hanya `restart: unless-stopped`, tanpa `healthcheck` | Worker hidup tetapi macet (koneksi RabbitMQ menggantung, handler deadlock) | `restart` tidak pernah terpicu karena container dianggap berjalan. Antrean menumpuk tanpa batas. | `restart: unless-stopped` | Tidak ada liveness probe; tidak ada alert `queue depth`/`job age` | **Sedang** |
| **R3.5** | Koneksi broker dibuat ulang per pesan | `events.py:46` — `pika.BlockingConnection` baru untuk setiap `publish_event` | Broker sedang restart atau jaringan terputus | Setiap percobaan menunggu `connection_attempts=3` × `retry_delay=2s` (`events.py:38-39`), sehingga throughput outbox turun drastis saat broker tidak stabil | Parameter retry koneksi sudah disetel | Tidak ada connection reuse/pooling; tidak ada backoff eksponensial pada loop outbox (tetap `sleep(1)`/`sleep(3)`) | **Sedang** |

**Titik kritis di luar cakupan yang tetap dicatat** (tidak dianalisis mendalam sesuai kesepakatan, tetapi relevan):

- **Nginx satu instance** (`docker-compose.yml:338-357`) adalah SPOF lapisan gateway: bila container ini OOM, seluruh API tidak dapat dijangkau meskipun semua service sehat.
- **Redis satu instance** (`docker-compose.yml:60-70`) — sudah dimitigasi di level aplikasi (fallback ke DB), tetapi belum ada replika.

---

## 4. Diagram Arsitektur yang Diperbaiki

![Arsitektur Perbaikan Reliability dan Failover](diagrams/arsitektur-failover.png)

Kotak bergaris hijau menandai komponen atau pengaturan **baru**. Penanda **R1/R2/R3** pada judul zona merujuk langsung ke Tabel Analisis Risiko di Bagian 3.

Perubahan pokok dibanding arsitektur eksisting:

| Zona | Kondisi Eksisting | Setelah Perbaikan |
|---|---|---|
| Gateway | 1 container Nginx | Load balancer + 2 Nginx identik, health check aktif |
| API | 1 instance per service, `/health` statis | Minimal 2 replika, readiness probe memeriksa DB, timeout + retry + circuit breaker |
| Async | RabbitMQ tanpa volume, DLQ pasif | RabbitMQ cluster + named volume, DLQ monitor + replay tool, alert |
| Data | 1 MySQL primary, tanpa backup | Primary + 2 read replica + backup/PITR + prosedur failover; Redis primary + replika |
| Observability | Prometheus + Grafana + Jaeger | Ditambah Alertmanager dan alert rules wajib |

---

## 5. Rincian Solusi Teknis

Setiap subbab mengikuti pola yang sama: **pola yang diterapkan → parameter konkret → fallback → padanan lokal vs produksi AWS → cara verifikasi.**

### 5.1 R1 — Data Layer

#### 5.1.1 Readiness probe yang benar (R1.3)

Pisahkan dua jenis probe. `liveness` hanya memeriksa proses; `readiness` memeriksa dependensi yang wajib ada agar request bisa dilayani.

```python
# common/poetry_common/observability.py (tambahan)
@app.get("/live")
def live():
    return {"status": "ok"}

@app.get("/ready")
def ready():
    checks = {}
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "fail"
    try:
        redis_client.ping()
        checks["cache"] = "ok"
    except Exception:
        checks["cache"] = "degraded"   # cache tidak wajib
    status = 200 if checks["database"] == "ok" else 503
    return JSONResponse(checks, status_code=status)
```

Aturan: **database** menentukan readiness (503 bila gagal), **cache** hanya *degraded* karena aplikasi sudah punya fallback ke DB (`cache.py:29-32`). Healthcheck Compose diarahkan ke `/ready`, bukan `/health`.

#### 5.1.2 Retry koneksi berjenjang + statement timeout (R2.3, R1.4)

```python
# common/poetry_common/db.py
from tenacity import retry, stop_after_attempt, wait_exponential_jitter, retry_if_exception_type
from sqlalchemy.exc import OperationalError, DBAPIError

engine = create_engine(
    database_url,
    pool_pre_ping=True,
    pool_recycle=1800,
    pool_size=5,
    max_overflow=5,                 # diturunkan: 15 -> 10 per proses
    pool_timeout=5,                 # gagal cepat, jangan menunggu 30 detik default
    connect_args={
        "connect_timeout": 3,
        "read_timeout": 5,
        "write_timeout": 5,
    },
    future=True,
)

@retry(
    retry=retry_if_exception_type((OperationalError,)),
    stop=stop_after_attempt(3),
    wait=wait_exponential_jitter(initial=0.2, max=2, jitter=0.2),
    reraise=True,
)
def with_db_retry(fn, *args, **kwargs):
    return fn(*args, **kwargs)
```

Hanya error **transien** (`OperationalError`: koneksi putus, timeout) yang di-retry. `IntegrityError` dan error validasi **tidak** boleh di-retry — kalau di-retry, like ganda bisa lolos ke jalur yang salah.

Tambahan pada level sesi MySQL, agar query "abu-abu" tidak menahan koneksi:

```python
# saat checkout koneksi
with engine.connect() as conn:
    conn.execute(text("SET SESSION max_execution_time = 2000"))  # milidetik
```

#### 5.1.3 Budget koneksi (R1.4)

Perbaikan angka, bukan hanya menambah kapasitas:

| Komponen | Proses | Pool maks | Total |
|---|---:|---:|---:|
| 6 API × 2 replika | 12 | 10 | 120 |
| 7 worker/projector | 7 | 10 | 70 |
| 6 outbox publisher | 6 | 5 | 30 |
| **Total** | **25** | — | **220** |

Dua langkah wajib: (a) set `max_connections=400` eksplisit pada MySQL agar 220 aman dengan ruang untuk operasi admin, **atau** (b) turunkan pool API menjadi 5 (`max_overflow=5` → 10) dan tambahkan **ProxySQL** sebagai connection pooler. Untuk demonstrasi kelas, langkah (a) cukup dan dapat dijelaskan; untuk produksi, (b) lebih benar karena pool per proses tidak pernah efisien pada skala besar.

#### 5.1.4 Read replica dan failover (R1.1, R1.2)

Pola **read/write split** pada service read-heavy saja:

| Service | Target baca | Alasan |
|---|---|---|
| Feed API | read replica | read-heavy, toleran terhadap lag beberapa detik |
| Search API | read replica | idem |
| Profile API | read replica | idem |
| Identity, Poetry, Like | primary | butuh konsistensi baca-setelah-tulis |
| Semua projector/worker | primary | menulis proyeksi |

Implementasi lokal (Docker Compose) memakai replika MySQL berbasis binlog:

```yaml
mysql-replica-1:
  image: mysql:8.4
  command: >
    --server-id=2 --relay-log=relay-bin
    --read-only=ON --super-read-only=ON
  environment:
    MYSQL_ROOT_PASSWORD: ${MYSQL_ROOT_PASSWORD}
  depends_on:
    mysql:
      condition: service_healthy
```

Bootstrap replika memakai `mysqldump --single-transaction --source-data=2` dari primary, lalu `CHANGE REPLICATION SOURCE TO ...; START REPLICA;`. **Catatan penting:** skema dibuat oleh `init_database()` di aplikasi (`db.py:51-76`), bukan oleh file SQL statis, sehingga replika harus di-bootstrap **setelah** primary selesai inisialisasi skema — bukan bersamaan.

Failover lokal bersifat **manual dan terdokumentasi** (promosi replika + pengarahan ulang `DATABASE_URL`), karena failover otomatis di Docker Compose satu host hanya memindahkan titik gagal. Yang penting untuk tugas ini adalah mekanismenya jelas dan RPO/RTO terukur.

| Skenario | RPO | RTO (lokal, manual) | RTO (AWS, Multi-AZ) |
|---|---|---|---|
| Primary crash, replika sehat | ≤ 1 detik (async replication) | 10–15 menit (promosi + redeploy config) | 60–120 detik (failover otomatis RDS) |
| Container MySQL hilang total | Bergantung backup terakhir | 30–60 menit (restore + replay binlog) | 5–15 menit (PITR) |
| Korupsi data logis | Sesuai jadwal backup | 30–60 menit | 15–60 menit (PITR ke titik waktu) |

Backup lokal:

```bash
# harian, disimpan di luar volume container
docker compose exec mysql sh -c \
  'mysqldump --single-transaction --source-data=2 --all-databases' \
  > backup/poetry-$(date +%Y%m%d-%H%M).sql
```

Jadwal yang diusulkan: full backup harian (retensi 7 hari) + binlog disimpan untuk PITR. Backup **wajib diuji restore**, karena backup yang belum pernah di-restore bukan backup.

#### 5.1.5 Padanan AWS

| Kebutuhan | Layanan AWS |
|---|---|
| Primary + failover otomatis | RDS for MySQL Multi-AZ |
| Read replica | RDS Read Replica (1–2, berbeda AZ) |
| Backup + PITR | RDS automated backup (retensi ≥ 7 hari) + manual snapshot |
| Connection pooling | RDS Proxy |
| Isolasi domain (R1.2) | Pisahkan instance untuk `identity_db` + `poetry_db` (jalur transaksi) dari `feed_db` + `search_db` (read model yang dapat dibangun ulang) |

Prioritas pemisahan jika anggaran terbatas: **identity+poetry (tidak dapat dibangun ulang) harus dipisahkan lebih dulu** dari feed/search (dapat di-rebuild dari event).

---

### 5.2 R2 — Synchronous Communication Path

#### 5.2.1 Peta rantai sinkron yang sebenarnya

Hasil penelusuran penting: **tidak ada pemanggilan HTTP antar-service** di dalam sistem ini. Setiap API hanya berbicara ke database dan Redis miliknya sendiri. Tidak ditemukan `httpx`, `requests`, atau `aiohttp` di `services/` maupun `common/`.

Karena itu rantai sinkron yang riil adalah:

```
Browser → Nginx → API (1 proses) → MySQL (pool) → response
```

Implikasi desain yang harus disampaikan jujur: *cascading failure* di sini **bukan** service A memanggil service B yang lambat, melainkan **DB yang lambat menjalar ke semua API sekaligus**, karena semuanya berbagi satu MySQL (R1.2). Circuit breaker tetap relevan, tetapi dipasang pada **API → MySQL**, bukan pada antarservice. Ini juga menjelaskan mengapa R1 dan R2 tidak dapat diperbaiki secara terpisah.

#### 5.2.2 Circuit breaker tiga status (R2.1)

```python
# common/poetry_common/resilience.py (baru)
import time, enum, threading

class State(enum.Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"

class CircuitBreaker:
    def __init__(self, failure_threshold=5, window_seconds=30,
                 open_seconds=15, half_open_probes=3):
        self.failure_threshold = failure_threshold
        self.window_seconds = window_seconds
        self.open_seconds = open_seconds
        self.half_open_probes = half_open_probes
        self._state = State.CLOSED
        self._failures = []
        self._opened_at = 0.0
        self._probes_ok = 0
        self._lock = threading.Lock()

    def before_call(self):
        with self._lock:
            if self._state is State.OPEN:
                if time.monotonic() - self._opened_at >= self.open_seconds:
                    self._state = State.HALF_OPEN
                    self._probes_ok = 0
                else:
                    raise CircuitOpenError("database circuit open")

    def on_success(self):
        with self._lock:
            if self._state is State.HALF_OPEN:
                self._probes_ok += 1
                if self._probes_ok >= self.half_open_probes:
                    self._state = State.CLOSED
                    self._failures.clear()
            else:
                self._failures.clear()

    def on_failure(self):
        with self._lock:
            now = time.monotonic()
            if self._state is State.HALF_OPEN:
                self._state = State.OPEN
                self._opened_at = now
                return
            self._failures = [t for t in self._failures if now - t < self.window_seconds]
            self._failures.append(now)
            if len(self._failures) >= self.failure_threshold:
                self._state = State.OPEN
                self._opened_at = now
```

Parameter yang diusulkan, dengan alasan:

| Parameter | Nilai | Alasan |
|---|---:|---|
| `failure_threshold` | 5 kegagalan | Cukup tinggi agar tidak terbuka karena satu request buruk |
| `window_seconds` | 30 detik | Sejalan dengan `scrape_interval` Prometheus (15 dtk) |
| `open_seconds` | 15 detik | Memberi DB waktu pulih; tidak terlalu lama hingga pengguna menyerah |
| `half_open_probes` | 3 request sukses | Mencegah flapping: satu kebetulan sukses belum cukup |

Alur status: **Closed** (normal) → 5 kegagalan dalam 30 dtk → **Open** (langsung fallback tanpa menyentuh DB) → 15 dtk → **Half-Open** (izinkan 3 probe) → 3 sukses → **Closed**; satu gagal → **Open** lagi.

#### 5.2.3 Timeout budget

Timeout disusun berlapis, dari luar ke dalam, agar lapisan dalam selalu gagal lebih dulu:

| Lapisan | Nilai | Bukti/Sumber |
|---|---:|---|
| Nginx `proxy_connect_timeout` | 3 dtk | `infra/nginx/default.conf:65` (sudah ada) |
| Nginx `proxy_read_timeout` | 15 dtk | `infra/nginx/default.conf:67` (sudah ada) |
| Statement timeout MySQL | 2 dtk | **baru** — jauh di bawah 15 dtk agar Nginx tidak memutus lebih dulu |
| `pool_timeout` | 5 dtk | **baru** — gagal cepat saat pool habis |
| Circuit breaker `open` | 15 dtk | **baru** |

Aturan penting: **timeout terdalam harus lebih kecil dari timeout pemanggil.** Saat ini hanya ada batas terluar (Nginx 15 dtk) tanpa batas dalam, sehingga DB dapat menahan request selama 15 detik penuh — inilah yang menghabiskan thread/koneksi.

#### 5.2.4 Bulkhead: pisahkan endpoint blocking dari event loop (R2.2)

Ini perbaikan paling berdampak dengan perubahan paling kecil. Endpoint `async def` yang memakai SQLAlchemy sinkron memblokir event loop. Dua pilihan:

**Opsi A (disarankan, perubahan minimal):** ubah endpoint menjadi `def` biasa. FastAPI otomatis menjalankannya di threadpool, sehingga satu query lambat tidak membekukan seluruh worker.

```python
# poetry_service/app/main.py
@app.post("/poems", status_code=status.HTTP_201_CREATED)
def create_poem(payload: PoemCreate, user: dict = Depends(current_user)):
    ...
```

**Opsi B (jika tetap `async def`):** bungkus pemanggilan blocking dengan `run_in_threadpool`.

```python
from starlette.concurrency import run_in_threadpool
result = await run_in_threadpool(do_blocking_db_work)
```

Batasi threadpool secara eksplisit sebagai bulkhead:

```python
import anyio
limiter = anyio.CapacityLimiter(20)   # default 40 terlalu longgar untuk I/O DB
```

Dengan limiter 20, saat DB lambat, maksimum 20 request menunggu; sisanya langsung mendapat 503 cepat alih-alih menggantung — inilah esensi bulkhead.

#### 5.2.5 Fallback per endpoint

| Endpoint | Fallback saat circuit Open | Status HTTP |
|---|---|---|
| `GET /feed`, `GET /search` | Sajikan cache Redis lama (abaikan TTL, maksimum 5 menit) | `200` + header `X-Stale: true` |
| `GET /profiles/{id}` | Sajikan cache lama, atau tampilkan username saja | `200` parsial |
| `POST /poems`, `PUT`, `DELETE` | Tolak dengan pesan jelas, jangan antrekan diam-diam | `503` + `Retry-After: 15` |
| `POST /likes` | Tolak | `503` + `Retry-After: 15` |
| `POST /auth/login` | Tolak (tidak ada fallback yang aman) | `503` |

Prinsip: **operasi baca boleh menurun kualitas, operasi tulis tidak boleh mengaku berhasil.** Menjawab `201` untuk puisi yang tidak tersimpan adalah kegagalan yang lebih buruk daripada `503`.

#### 5.2.6 Mengurangi cache stampede (R2.4)

Ganti invalidasi global `feed:*` (`feed_service/app/projector.py:162`) dengan invalidasi selektif, dan tambahkan single-flight:

```python
# invalidasi selektif: hanya halaman pertama dan detail puisi terkait
cache_delete_pattern(redis_client, f"feed:latest:*")      # halaman pertama saja
cache_delete_pattern(redis_client, f"feed:poem:{poem_id}")
# halaman popular tidak dihapus per-like; biarkan TTL 25 detik bekerja
```

```python
# single-flight: hanya satu proses yang mengisi ulang cache
lock_key = f"lock:{cache_key}"
if redis_client.set(lock_key, "1", nx=True, ex=5):
    try:
        value = load_from_db()
        cache_set(redis_client, cache_key, value, ttl=25)
    finally:
        redis_client.delete(lock_key)
else:
    time.sleep(0.05)          # beri kesempatan pengisi selesai
    value = cache_get(redis_client, cache_key) or load_from_db()
```

#### 5.2.7 Padanan AWS

| Kebutuhan | Layanan AWS |
|---|---|
| Replika API aktif-aktif | ECS Service `desired_count ≥ 2` di beberapa AZ |
| Health check aktif | ALB target group health check ke `/ready` (interval 10 dtk, unhealthy 3×) |
| Timeout & retry | ALB idle timeout 15 dtk; retry di level SDK, bukan retry buta |
| Circuit breaker terkelola | App Mesh / service mesh, atau tetap di aplikasi (lebih sederhana) |
| Autoscaling | ECS Application Auto Scaling berdasarkan RPS/CPU |

---

### 5.3 R3 — Asynchronous dan Broker Path

#### 5.3.1 Persistensi broker (R3.1)

```yaml
rabbitmq:
  image: rabbitmq:4-management
  volumes:
    - rabbitmq_data:/var/lib/rabbitmq      # WAJIB: tanpa ini queue + DLQ hilang
  environment:
    RABBITMQ_DEFAULT_USER: ${RABBITMQ_DEFAULT_USER}
    RABBITMQ_DEFAULT_PASS: ${RABBITMQ_DEFAULT_PASS}
  healthcheck:
    test: ["CMD", "rabbitmq-diagnostics", "-q", "ping"]
    interval: 10s
    timeout: 5s
    retries: 10

volumes:
  rabbitmq_data:
```

Untuk produksi, gunakan **quorum queue** (bukan classic mirrored) agar replikasi pesan tahan kegagalan satu node:

```python
channel.queue_declare(
    queue=queue_name,
    durable=True,
    arguments={
        "x-queue-type": "quorum",           # replikasi Raft ke 3 node
        "x-dead-letter-exchange": DEAD_EXCHANGE,
        "x-dead-letter-routing-key": queue_name,
    },
)
```

Catatan: quorum queue tidak mendukung `x-message-ttl` per-queue dengan cara yang sama pada retry bertingkat, sehingga desain retry perlu disesuaikan menjadi **delayed message plugin** atau retry queue terpisah tanpa quorum (campuran tipe queue diperbolehkan). Ini konsekuensi desain yang harus disadari, bukan detail sepele.

#### 5.3.2 Head-of-line blocking pada outbox (R3.2) — temuan prioritas

Kode saat ini (`outbox.py:37-44`) selalu mengambil **satu baris tertua** yang belum terbit. Jika baris itu tidak pernah bisa terbit, tidak ada event di belakangnya yang akan terkirim. Sistem tetap "sehat" secara HTTP, tetapi feed/search membeku tanpa error.

Perbaikan: batasi percobaan, lalu keluarkan baris bermasalah dari jalur utama.

```python
MAX_OUTBOX_ATTEMPTS = 10

with factory.begin() as db:
    statement = (
        select(OutboxEvent)
        .where(
            OutboxEvent.published_at.is_(None),
            OutboxEvent.attempts < MAX_OUTBOX_ATTEMPTS,   # lewati yang sudah menyerah
        )
        .order_by(OutboxEvent.created_at)
        .limit(20)                                        # batch, bukan satu
        .with_for_update(skip_locked=True)
    )
    rows = db.scalars(statement).all()
    for row in rows:
        try:
            publish_event(json.loads(row.payload))
            row.published_at = utcnow()
        except Exception as exc:
            row.attempts += 1
            row.last_error = str(exc)[:2000]
            if row.attempts >= MAX_OUTBOX_ATTEMPTS:
                row.failed_at = utcnow()      # kolom baru: karantina
```

Tambahan yang diperlukan:

1. **Kolom `failed_at`** pada model `OutboxEvent` (`common/poetry_common/models.py`) sebagai penanda karantina.
2. **Metrik** `outbox_pending{service}`, `outbox_failed_total{service}`, dan `outbox_oldest_age_seconds{service}` — metrik terakhir adalah deteksi paling andal untuk head-of-line blocking, karena nilainya terus naik meski antrean "kosong".
3. **Alert** bila `outbox_oldest_age_seconds > 60`.
4. **Prosedur operator**: periksa `failed_at IS NOT NULL`, perbaiki penyebabnya (mis. ukuran payload), lalu reset `attempts=0, failed_at=NULL` agar dicoba ulang.

Batching (limit 20) juga menaikkan throughput dan mengurangi jumlah koneksi broker yang dibuka — mengatasi sebagian R3.5.

#### 5.3.3 Idempotency — sudah benar, cukup dipertahankan (R3.1 pendukung)

Pola yang ada sudah tepat dan **tidak perlu diubah**: `ProcessedEvent` ditulis dalam transaksi yang sama dengan proyeksi (`feed_service/app/projector.py:29-30,160`). Artinya bila worker crash setelah commit, pesan di-redeliver dan `ProcessedEvent` mencegah duplikasi; bila crash sebelum commit, seluruh proyeksi dibatalkan dan pesan diproses ulang dengan bersih. Ini menjawab langsung pertanyaan tugas: **pesan tidak hilang dan tidak terduplikasi**, dengan syarat broker persisten (R3.1).

#### 5.3.4 Monitor dan replay DLQ (R3.3)

Tambahkan eksportir metrik DLQ. Karena plugin `rabbitmq_prometheus` sudah aktif (`docker-compose.yml:45`), metrik `rabbitmq_queue_messages{queue=~".*\\.dlq"}` sudah tersedia — yang kurang adalah **aturan alert** dan **alat replay**.

```yaml
# infra/prometheus/rules/poetry-alerts.yml (baru)
groups:
  - name: poetry-reliability
    rules:
      - alert: DlqNotEmpty
        expr: sum by (queue) (rabbitmq_queue_messages{queue=~".*\\.dlq"}) > 0
        for: 5m
        labels: {severity: warning}
        annotations:
          summary: "Pesan masuk DLQ {{ $labels.queue }}"
          description: "Ada pesan gagal diproses berulang; periksa log worker dan jalankan replay setelah perbaikan."

      - alert: QueueBacklog
        expr: sum by (queue) (rabbitmq_queue_messages_ready) > 1000
        for: 10m
        labels: {severity: warning}
        annotations:
          summary: "Antrean {{ $labels.queue }} menumpuk"

      - alert: OutboxStuck
        expr: max by (service) (outbox_oldest_age_seconds) > 60
        for: 2m
        labels: {severity: critical}
        annotations:
          summary: "Outbox {{ $labels.service }} macet > 60 detik"

      - alert: WorkerNoConsumers
        expr: sum by (queue) (rabbitmq_queue_consumers) == 0
        for: 5m
        labels: {severity: critical}
        annotations:
          summary: "Tidak ada consumer untuk {{ $labels.queue }}"

      - alert: DatabaseUnready
        expr: up{job="api-services"} == 0
        for: 2m
        labels: {severity: critical}
```

Alert `WorkerNoConsumers` penting karena menangkap kasus R3.4: worker hidup tetapi tidak terhubung ke queue.

Alat replay DLQ (menggunakan `rabbitmqadmin`/`pika`, dijalankan manual oleh operator):

```python
# scripts/replay_dlq.py (baru)
# Pindahkan pesan dari <queue>.dlq kembali ke exchange utama setelah penyebab diperbaiki.
# Wajib: reset header x-retry-count agar pesan mendapat jatah retry baru.
for method, properties, body in drain(f"{queue}.dlq", limit=100):
    headers = dict(properties.headers or {})
    headers["x-retry-count"] = 0
    channel.basic_publish(
        exchange="poetry.events",
        routing_key=properties.headers.get("x-original-routing-key", "poem.created"),
        body=body,
        properties=pika.BasicProperties(delivery_mode=2, headers=headers),
    )
```

Perlu diperhatikan: pesan DLQ **kehilangan routing key aslinya** kecuali disimpan di header. Perbaikan kecil yang diperlukan pada `events.py`: simpan `x-original-routing-key` saat memindahkan pesan ke DLQ (`events.py:177-184`). Tanpa itu, replay harus menebak jenis event — berisiko memproses event dengan handler yang salah.

#### 5.3.5 Worker liveness (R3.4)

Worker tidak dapat memakai HTTP healthcheck, tetapi dapat menulis heartbeat ke Redis setiap kali satu pesan selesai diproses:

```python
# di dalam on_message setelah basic_ack
redis_client.set(f"worker:heartbeat:{service_name}", time.time(), ex=60)
```

Alert: `time() - worker_heartbeat_timestamp > 60` selama antrean tidak kosong. Ini membedakan "worker sehat tetapi tidak ada kerja" dari "worker macet dengan antrean menumpuk" — pembedaan yang tidak bisa dilakukan `restart: unless-stopped`.

#### 5.3.6 Connection reuse untuk publisher (R3.5)

`publish_event` membuka koneksi baru per pesan (`events.py:46`). Untuk outbox publisher yang memproses batch, gunakan satu koneksi panjang dengan reconnect:

```python
class Publisher:
    def __init__(self):
        self._conn = None
        self._channel = None

    def _ensure(self):
        if self._conn is None or self._conn.is_closed:
            self._conn = pika.BlockingConnection(rabbitmq_parameters())
            self._channel = self._conn.channel()
            self._channel.confirm_delivery()
        return self._channel

    def publish(self, event):
        channel = self._ensure()
        try:
            channel.basic_publish(...)
        except (pika.exceptions.AMQPConnectionError, pika.exceptions.ChannelClosedByBroker):
            self._conn = None          # paksa reconnect pada pesan berikutnya
            raise
```

Tambahkan backoff eksponensial pada loop utama outbox, bukan `sleep(3)` tetap (`outbox.py:62`): 1 → 2 → 4 → 8 → maksimum 30 detik.

#### 5.3.7 Padanan AWS

| Kebutuhan | Layanan AWS |
|---|---|
| Broker tahan gangguan | Amazon MQ for RabbitMQ (cluster, multi-AZ) |
| DLQ + replay | Amazon MQ + Lambda/Script replay; metrik CloudWatch |
| Alerting | CloudWatch Alarms → SNS; atau Prometheus tetap dipertahankan |
| Worker scaling | ECS Service autoscaling berdasarkan `ApproximateNumberOfMessages` |

---

## 6. Rencana Verifikasi Kegagalan

Belum dieksekusi. Perintah di bawah adalah rencana pembuktian yang harus dijalankan sebelum klaim "sudah failover" dibuat. Setiap uji mencatat: waktu mulai, waktu pulih, jumlah request gagal, dan status akhir data.

| Uji | Perintah | Ekspektasi setelah perbaikan | Risiko yang dibuktikan |
|---|---|---|---|
| **T1** Primary DB mati | `docker compose stop mysql` | `/ready` → 503; API mengembalikan 503 cepat (< 2 dtk), bukan menggantung 15 dtk; feed menyajikan cache `X-Stale: true` | R1.1, R1.3, R2.1 |
| **T2** DB lambat | `docker compose exec mysql mysql -e "SELECT SLEEP(10)"` berulang | Statement timeout 2 dtk memutus query; circuit breaker membuka setelah 5 kegagalan; endpoint lain tetap responsif | R2.1, R2.3, R2.2 |
| **T3** Worker crash di tengah proses | `docker compose kill -9 auto-tagging-worker` saat memproses | Pesan di-redeliver; `ProcessedEvent` mencegah duplikasi; tidak ada hasil ganda di `analysis_results` | R3.1 |
| **T4** RabbitMQ restart | `docker compose restart rabbitmq` | Queue dan isi DLQ **masih ada** setelah restart (membuktikan volume bekerja) | R3.1 |
| **T5** Pesan poison | Kirim event dengan payload tidak valid | Setelah 3 retry (2/5/15 dtk) masuk DLQ; alert `DlqNotEmpty` menyala; replay berhasil setelah payload diperbaiki | R3.3 |
| **T6** Outbox macet | Buat satu event yang gagal terbit permanen | Event berikutnya **tetap terkirim**; event bermasalah masuk karantina setelah 10 percobaan; alert `OutboxStuck` menyala | R3.2 |
| **T7** Redis mati | `docker compose stop redis` | Read endpoint tetap `200` dari DB; metrik `cache_operations_total{result="error"}` naik; tidak ada 500 | R2.4 |
| **T8** Nginx mati | `docker compose stop nginx` (setelah ada 2 replika + LB) | Trafik dialihkan ke Nginx kedua; tidak ada downtime terdeteksi pengguna | SPOF gateway |
| **T9** Scale worker | `docker compose up -d --scale auto-tagging-worker=3` | Queue depth turun; throughput naik terukur | R3.4 |

Bukti yang harus dikumpulkan per uji: tangkapan layar Grafana (sebelum/sesudah), log worker, output `rabbitmqctl list_queues name messages consumers`, dan hitungan baris database.

---

## 7. Pemetaan ke SLI/SLO

Target diambil dari [`TEST_PLAN_SLO.md`](TEST_PLAN_SLO.md) agar tidak muncul dua set angka yang berbeda.

| SLI | Target | Perbaikan yang berkontribusi | Metrik pengukuran |
|---|---|---|---|
| Availability API inti | ≥ 99,5% / sesi uji 1 jam | Replika API, readiness probe, circuit breaker, fallback cache | `http_requests_total{status=~"5.."}` / total |
| Feed latency p95 | < 500 ms | Read replica, statement timeout, invalidasi cache selektif | `http_request_duration_seconds` route Feed |
| Search latency p95 | < 500 ms | Read replica, index (`LIKE '%..%'` diganti FULLTEXT), timeout | `http_request_duration_seconds` route Search |
| Submit latency p95 | < 500 ms | Outbox (tidak menunggu NLP) — sudah terpenuhi desainnya | `http_request_duration_seconds` route `POST /poems` |
| Auto-tagging completion p95 | < 30 dtk | Broker persisten, worker replicable, heartbeat | `event_processing_duration_seconds` |
| Event processing error | < 1% setelah retry | Retry bertingkat + DLQ + alert | `event_processing_errors_total`, jumlah DLQ |
| Redis error tidak menyebabkan read gagal | 100% | Fallback cache-aside (sudah ada) | `cache_operations_total{result="error"}` vs 5xx |

**Catatan kejujuran:** angka di atas adalah target, bukan hasil. Laporan hasil uji harus menyebutkan jendela waktu, jumlah request, dan keterbatasan lingkungan (satu host, dataset kecil).

---

## 8. Batasan dan Asumsi

1. **Audit statis.** Stack belum dijalankan, sehingga seluruh temuan adalah analisis konfigurasi. Tidak ada klaim tentang perilaku terukur.
2. **Satu host.** Docker Compose pada satu laptop tidak membuktikan High Availability lintas host/AZ. Yang dibuktikan adalah pemisahan proses, restart, replikasi logis, dan mekanisme failover yang benar secara desain.
3. **Satu container MySQL.** Delapan database terpisah secara logis (schema, user, grant) tetapi berbagi satu *failure domain* fisik. Ini disadari dan dicatat sebagai R1.2, bukan diklaim sebagai database-per-service penuh.
4. **Tidak ada pemanggilan sinkron antarservice.** Rantai sinkron riil adalah Nginx → API → MySQL. Circuit breaker dipasang di titik itu, bukan pada pemanggilan yang tidak ada.
5. **Angka parameter** (ambang circuit breaker, retry, timeout, alert) adalah usulan awal berbasis praktik umum dan konfigurasi eksisting, belum dikalibrasi dengan beban nyata.
6. **Biaya AWS** tidak dihitung. Pemetaan layanan bersifat arsitektural.
7. **Kode pada Bagian 5 adalah usulan**, bukan perubahan yang sudah diterapkan. Implementasi memerlukan perubahan pada `common/poetry_common/`, `docker-compose.yml`, `infra/prometheus/`, dan beberapa service.

---

## 9. Rujukan Bukti

| Berkas | Baris | Dipakai untuk |
|---|---|---|
| `docker-compose.yml` | 28-41 | MySQL tunggal, healthcheck |
| `docker-compose.yml` | 43-58 | RabbitMQ tanpa volume (R3.1) |
| `docker-compose.yml` | 60-70 | Redis tunggal |
| `docker-compose.yml` | 89-94 | Healthcheck API memakai `/health` statis |
| `docker-compose.yml` | 188-235, 254-265, 284-295, 314-325 | Worker tanpa healthcheck (R3.4) |
| `docker-compose.yml` | 338-357 | Nginx satu instance |
| `infra/nginx/default.conf` | 65, 67 | Timeout 3 dtk / 15 dtk |
| `infra/nginx/default.conf` | 1-3, 90-136 | Rate limit dan routing |
| `infra/mysql/init/01-databases.sql` | 1-8 | 8 schema dalam satu server (R1.2) |
| `common/poetry_common/db.py` | 24-31 | Pool 5+10, tanpa timeout (R1.4, R2.3) |
| `common/poetry_common/db.py` | 38-48 | `wait_for_database` hanya saat start |
| `common/poetry_common/outbox.py` | 37-44, 52-55 | Head-of-line blocking (R3.2) |
| `common/poetry_common/outbox.py` | 62 | Backoff tetap 3 dtk (R3.5) |
| `common/poetry_common/events.py` | 38-39 | Retry koneksi broker |
| `common/poetry_common/events.py` | 46 | Koneksi baru per publish (R3.5) |
| `common/poetry_common/events.py` | 95-114 | Retry bertingkat + DLQ (sudah ada) |
| `common/poetry_common/events.py` | 129, 146, 160-188 | Prefetch, ack manual, jalur gagal |
| `common/poetry_common/cache.py` | 29-32, 40-42 | Fallback cache best-effort (sudah ada) |
| `services/feed_service/app/projector.py` | 29-30, 160 | Idempotency transaksional (sudah ada) |
| `services/feed_service/app/projector.py` | 162 | Invalidasi cache global (R2.4) |
| `services/poetry_service/app/main.py` | 68, 87, 97, 106, 128 | `async def` + I/O blocking (R2.2) |
| `services/like_service/app/main.py` | 65, 102, 131, 150 | `async def` + I/O blocking (R2.2) |
| `services/*/app/main.py` | `/health` | Readiness palsu (R1.3) |
| `services/search_service/app/main.py` | 64-75 | `LIKE '%..%'` tanpa index (R2.3) |
| `infra/prometheus/prometheus.yml` | 1-86 | Tanpa `rule_files` (R3.3) |
| `infra/grafana/dashboards/social-poetry-overview.json` | 52-59 | Panel tanpa DLQ (R3.3) |
| `docs/TEST_PLAN_SLO.md` | 7-16, 34-58 | Target SLO dan uji reliability |
| `docs/AWS_DEPLOYMENT.md` | 51-62 | Persyaratan HA di AWS |
