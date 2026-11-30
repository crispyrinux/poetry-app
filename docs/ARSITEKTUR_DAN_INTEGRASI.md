# Rancangan Teknis dan Integrasi Social Poetry Platform

## 1. Ruang lingkup

Paket ini mengubah backend aplikasi Tugas 1 yang sebelumnya terpusat pada PHP Session dan satu database menjadi platform publikasi puisi dengan service-service terpisah. Frontend baru menyediakan Explore, Search, profil penulis, riwayat karya, CRUD puisi, like, serta status hasil Auto-tagging dan Ekstraksi Tema.

Pembagian kerja MVP kelompok:

| Anggota | Kapabilitas | Implementasi |
|---|---|---|
| Rafael | Auto-tagging | `services/auto_tagging_service` |
| Diayu | Ekstraksi tema | `services/theme_extraction_service` |
| Yazid | Public Poetry Feed | `services/feed_service` |
| Kenji | Search keyword | `services/search_service` |

Service pendukung yang diperlukan agar aplikasi dapat digunakan secara utuh:

| Service | Tanggung jawab |
|---|---|
| Identity Service | Register, login, JWT, refresh-token rotation, logout |
| Profile Service | Profil publik, edit bio/nama/avatar, proyeksi akun baru |
| Poetry Command Service | Create/update/delete, My Poems, ownership, visibility |
| Like Service | Like/unlike, status, unique relation |

Auto-tagging dan Theme Extraction masing-masing mempunyai worker dan database sendiri. Feed dan Search masing-masing mempunyai API baca, database/read model, serta consumer/indexer.

## 2. Batas service

Batas service dibuat berdasarkan kapabilitas bisnis dan pola beban, bukan satu endpoint per service.

- Identity mengelola kredensial dan token.
- Profile mengelola atribut profil yang dapat dilihat publik.
- Poetry Command adalah pemilik canonical data puisi dan aturan ownership.
- Auto-tagging menghasilkan keyword dari teks puisi.
- Theme Extraction mengklasifikasikan tema dari daftar tema yang disepakati.
- Feed Query menyediakan read model untuk Explore dan histori publik penulis.
- Search mengelola read model pencarian berdasarkan judul, isi, tag, dan tema.
- Like mengelola relasi unik pengguna dan puisi serta read projection status visibilitas puisi agar Like hanya diberikan pada karya publik.

Create, Update, dan Delete tetap berada pada satu Poetry Command Service karena semuanya mengelola aggregate puisi yang sama. Worker untuk API atau proyeksi dapat dijalankan sebagai container terpisah, tetapi tetap bagian dari kapabilitas service terkait.

## 3. Diagram arsitektur konseptual

```mermaid
flowchart TB
    Browser[Browser / Frontend]
    CDN[CloudFront / CDN - opsional di AWS]
    Nginx[Nginx Reverse Proxy / Gateway]
    Browser --> Nginx
    CDN -. static frontend di AWS .-> Browser

    subgraph APIs[HTTP API - request/response]
      Identity[Identity Service]
      Profile[Profile Service]
      Poetry[Poetry Command Service]
      Feed[Feed Query Service]
      Search[Search Service]
      Like[Like Service]
    end
    Nginx --> Identity
    Nginx --> Profile
    Nginx --> Poetry
    Nginx --> Feed
    Nginx --> Search
    Nginx --> Like

    subgraph Broker[RabbitMQ - topic exchange poetry.events]
      Events[(poetry.events)]
    end
    Poetry -->|poem.created / updated / deleted| Events
    Identity -->|user.registered| Events
    Profile -->|profile.updated| Events
    Like -->|like.created / like.removed| Events

    Events --> QAuto[Queue auto-tagging]
    Events --> QTheme[Queue theme extraction]
    Events --> QFeed[Queue feed projection]
    Events --> QSearch[Queue search indexing]
    Events --> QStatus[Queue poetry status]
    Events --> QProfile[Queue profile projection]
    Events --> QLike[Queue like poem projection]

    QAuto --> Auto[Auto-tagging Worker]
    QTheme --> Theme[Theme Extraction Worker]
    Auto -->|poem.analyzed: auto_tagging| Events
    Theme -->|poem.analyzed: theme_extraction| Events
    QFeed --> FeedWorker[Feed Projector]
    QSearch --> SearchWorker[Search Indexer]
    QStatus --> StatusWorker[Poetry Status Projector]
    QProfile --> ProfileWorker[Profile Projector]
    QLike --> LikeWorker[Like Projection Worker]

    subgraph Databases[Database per service - local: satu cluster, schema dan user terpisah]
      IDB[(identity_db)]
      PFB[(profile_db)]
      PDB[(poetry_db)]
      ADB[(analysis_db)]
      TDB[(theme_db)]
      FDB[(feed_db)]
      SDB[(search_db)]
      LDB[(like_db)]
    end
    Identity --> IDB
    Profile --> PFB
    Poetry --> PDB
    Auto --> ADB
    Theme --> TDB
    Feed --> FDB
    FeedWorker --> FDB
    Search --> SDB
    SearchWorker --> SDB
    Like --> LDB
    LikeWorker --> LDB
    StatusWorker --> PDB
    ProfileWorker --> PFB

    Redis[(Redis Cache)]
    Feed <--> Redis
    Search <--> Redis
    Profile <--> Redis
    FeedWorker -->|invalidate feed keys| Redis
    SearchWorker -->|invalidate search keys| Redis

    Prometheus[Prometheus]
    Grafana[Grafana]
    Jaeger[Jaeger / OTLP]
    APIs -. metrics + traces .-> Prometheus
    Auto -. metrics + traces .-> Prometheus
    Theme -. metrics + traces .-> Prometheus
    FeedWorker -. metrics + traces .-> Prometheus
    SearchWorker -. metrics + traces .-> Prometheus
    Broker -. queue metrics .-> Prometheus
    Prometheus --> Grafana
    APIs -. traces .-> Jaeger
    Auto -. traces .-> Jaeger
    Theme -. traces .-> Jaeger
```

Diagram ini adalah target logis. `docker-compose.yml` menjalankan seluruh komponen untuk development pada satu host. Deployment produksi dapat memindahkan setiap container ke ECS/Kubernetes dan database ke layanan terkelola.

## 4. Synchronous dan asynchronous

### 4.1 Synchronous

Dipakai ketika browser memerlukan jawaban langsung:

- Register dan login.
- Membaca Explore/Feed.
- Membuka profil publik dan histori karya publik.
- Search.
- Create/update/delete puisi (response hanya mengonfirmasi operasi canonical di Poetry DB).
- Like/unlike.

Contoh submit:

1. Browser mengirim `POST /api/poems` melalui Nginx.
2. Poetry Command memvalidasi JWT dan payload.
3. Poetry Command menyimpan puisi dan record outbox dalam transaksi DB yang sama.
4. API langsung mengembalikan `201 Created` dengan status analisis `PENDING`.

### 4.2 Asynchronous

Dipakai untuk pekerjaan yang tidak perlu menahan response awal:

- Auto-tagging.
- Ekstraksi tema.
- Pembaruan Feed read model.
- Pembaruan Search index.
- Pembaruan status analisis canonical di Poetry DB.
- Pembersihan like ketika puisi dihapus.

Alur submit:

```mermaid
sequenceDiagram
    participant UI as Browser
    participant N as Nginx
    participant P as Poetry Command
    participant DB as poetry_db + outbox
    participant R as RabbitMQ
    participant A as Auto-tagging Worker
    participant T as Theme Worker
    participant F as Feed Projector
    participant S as Search Indexer
    UI->>N: POST /api/poems
    N->>P: POST /poems + JWT
    P->>DB: INSERT poem + outbox(poem.created)
    P-->>UI: 201 Created, status=PENDING
    Note over P,DB: Outbox publisher mengirim event setelah transaksi commit
    DB->>R: poem.created
    par Auto-tagging
      R->>A: Queue auto-tagging
      A->>A: YAKE extraction
      A->>R: poem.analyzed (analysis_type=auto_tagging)
    and Ekstraksi tema
      R->>T: Queue theme extraction
      T->>T: Theme dictionary scoring
      T->>R: poem.analyzed (analysis_type=theme_extraction)
    and Feed projection
      R->>F: poem.created
      F->>F: Upsert feed read model
    and Search projection
      R->>S: poem.created
      S->>S: Upsert search document
    end
    R->>F: dua event poem.analyzed
    F->>F: Update tag/theme read model
    R->>S: dua event poem.analyzed
    S->>S: Update search document
    R->>P: dua event poem.analyzed
    P->>P: Update tags/themes dan status
```

RabbitMQ memakai topic exchange `poetry.events`. Setiap consumer mempunyai queue sendiri. Auto-tagging dan Theme Extraction tidak boleh berbagi satu queue karena keduanya harus menerima event puisi yang sama.

## 5. Event contract

Semua event memakai envelope:

```json
{
  "event_id": "UUID",
  "event_type": "poem.created",
  "occurred_at": "UTC ISO-8601 timestamp",
  "correlation_id": "UUID/request id",
  "trace_context": {"traceparent": "..."},
  "data": {}
}
```

Nama event dan routing key yang dipakai:

| Event | Publisher | Subscriber/queue |
|---|---|---|
| `user.registered` | Identity | Profile projection |
| `profile.updated` | Profile | Feed projection |
| `poem.created` | Poetry Command | Auto-tagging, Theme, Feed, Search |
| `poem.updated` | Poetry Command | Auto-tagging, Theme, Feed, Search |
| `poem.deleted` | Poetry Command | Auto-tagging, Theme, Feed, Search, Like cleanup |
| `poem.analyzed` | Auto-tagging / Theme | Feed, Search, Poetry status |
| `like.created` | Like | Feed projection |
| `like.removed` | Like | Feed projection |

Lihat [`EVENT_CONTRACT.md`](EVENT_CONTRACT.md) untuk payload lengkap.

## 6. Reliability EDA

- **Transactional Outbox:** setiap service yang menerbitkan event menyimpan perubahan bisnis dan record outbox dalam transaksi database lokal yang sama. Publisher terpisah mengirim record outbox ke RabbitMQ.
- **Publisher confirms:** publisher memeriksa konfirmasi RabbitMQ sebelum menandai outbox sebagai terkirim.
- **At-least-once:** event dapat terkirim ulang jika publisher berhenti setelah broker menerima pesan tetapi sebelum database menandai published. Karena itu consumer harus idempotent.
- **ProcessedEvent:** consumer menyimpan `event_id` yang sudah diproses dalam transaksi yang sama dengan hasil proyeksi.
- **Poem version:** hasil analisis dikaitkan dengan `poem_version`, sehingga hasil lama tidak menimpa hasil terbaru.
- **Tombstone:** service read-model dan worker mencatat puisi yang dihapus agar event analisis terlambat tidak menghidupkan kembali karya yang sudah dihapus.
- **Retry/DLQ:** tiap queue mempunyai retry queue bertingkat (2, 5, 15 detik) dan DLQ khusus. Pesan retry kembali hanya ke queue consumer asal, bukan difan-out ke consumer lain.
- **Prefetch:** nilai default 1 membatasi jumlah pekerjaan yang belum di-ack per worker.

## 7. Stateless dan keamanan

- Access token JWT HS256 berumur pendek (default 30 menit).
- Setiap API memvalidasi signature, `iss`, `aud`, `iat`, dan `exp`.
- Refresh token berupa opaque token acak, hanya hash SHA-256 disimpan di Identity DB, berlaku tujuh hari dan dirotasi setiap refresh.
- Refresh token dikirim sebagai cookie `HttpOnly`, `SameSite=Lax`; set `COOKIE_SECURE=true` pada HTTPS production.
- Backend tidak menyimpan session pengguna pada RAM lokal instance.
- Password di-hash dengan Argon2.
- Endpoint perubahan puisi memeriksa `author_id` dari JWT; ID penulis tidak dipercaya dari request body.
- Draft/private poem tidak masuk Feed atau Search publik.
- API berada di belakang Nginx. Port MySQL, Redis, RabbitMQ AMQP, dan endpoint internal tidak dipublikasikan ke internet.

## 8. Database-per-Service

| Database | Pemilik | Isi |
|---|---|---|
| `identity_db` | Identity | users, refresh tokens, outbox |
| `profile_db` | Profile | profiles, processed events, outbox |
| `poetry_db` | Poetry Command | poems, outbox, processed events |
| `analysis_db` | Auto-tagging | analysis results, deleted poem tombstones, outbox |
| `theme_db` | Theme | theme results, deleted poem tombstones, outbox |
| `feed_db` | Feed | feed read model, tombstones, processed events |
| `search_db` | Search | search documents, tombstones, processed events |
| `like_db` | Like | poem likes, tombstones, outbox, processed events |

Pada Docker Compose lokal, delapan database berada dalam satu MySQL container untuk mengurangi kebutuhan resource laptop. Database, credential, dan kepemilikan tabel tetap terpisah, serta tidak ada cross-database SQL. Hal ini memenuhi database-per-service secara logis untuk demonstrasi, tetapi MySQL container tunggal masih merupakan shared failure domain. Untuk produksi/HA, pisahkan cluster/instance database sesuai kebutuhan dan aktifkan backup/failover.

## 9. Redis dan multi-tier caching

Cache yang digunakan:

| Data | Cache key | TTL | Invalidasi |
|---|---|---:|---|
| Latest Feed | `feed:latest:{limit}:{cursor}` | 25 detik | poem create/update/delete, like/profile event |
| Popular Feed | `feed:popular:{limit}:first` | 25 detik | perubahan like/poem |
| Detail public poem | `feed:poem:{poem_id}` | 60 detik | perubahan/deletion puisi |
| Histori penulis | `feed:user:{user_id}:{limit}:{cursor}` | 25 detik | perubahan puisi/visibility |
| Profil publik | `profile:{user_id}` | 120 detik | profile update |
| Search result | `search:{normalized_query}:{limit}` | 20 detik | poem/tag/theme/visibility event |

Strategi aplikasi adalah cache-aside. Jika Redis tidak tersedia, request tetap mencoba membaca database dan tidak gagal hanya karena cache mati. Cache bukan source of truth.

Tier yang digunakan pada development:
1. Browser cache untuk asset frontend statis (Nginx TTL pendek; HTML tidak disimpan).
2. Nginx sebagai reverse proxy/static asset server.
3. Redis sebagai application cache untuk feed, profil, dan hasil search.
4. Buffer pool MySQL untuk page/index yang sering diakses.

Saat AWS digunakan, CloudFront dapat menjadi edge cache untuk frontend statis dan media S3. Cache API pribadi/berotorisasi tidak boleh disimpan publik.

## 10. Frontend

Frontend menggunakan HTML, CSS, dan vanilla JavaScript agar ringan dan mudah dipahami. Nginx menyajikan file statis dan menjadi satu origin untuk endpoint API melalui prefix:

- `/api/auth/*`
- `/api/profiles/*`
- `/api/poems/*`
- `/api/feed/*`
- `/api/search`
- `/api/likes/*`

Halaman yang tersedia:
- Explore: Latest dan Popular.
- Search: judul, isi, keyword, tema.
- My Poems: riwayat semua karya pemilik (termasuk private) dan CRUD.
- Public Profile: nama, bio, avatar, riwayat karya public.
- Detail poem: teks lengkap dan metadata tag/tema.
- Login/Register dan Edit Profile.

## 11. Observability

### Metrics

Prometheus scrape:
- HTTP request count, HTTP duration.
- Cache hit/miss/error/set.
- Event processed/error/duration.
- RabbitMQ queue metrics melalui plugin `rabbitmq_prometheus`.

### Tracing

OpenTelemetry membuat span untuk HTTP request dan consumer event. `trace_context` disisipkan dalam event envelope agar trace dapat dilanjutkan lintas service. Jaeger menerima OTLP HTTP di port 4318.

### Dashboard

Grafana memakai Prometheus sebagai datasource. RabbitMQ Management UI dapat diakses lokal untuk melihat queue, consumer, unacked, dan DLQ.

### Usulan SLI/SLO MVP

Target berikut adalah target awal untuk pengujian kelas, bukan klaim layanan produksi:
- Availability HTTP read path minimal 99,5% selama window pengujian terukur.
- 95% request Feed/Search p95 < 500 ms pada dataset dan beban uji yang didefinisikan.
- 95% job Auto-tagging + Theme selesai < 30 detik setelah event diterbitkan pada beban uji yang didefinisikan.
- Error processing event < 1% selama pengujian normal; pesan yang gagal berulang harus terlihat di DLQ.
- Redis error tidak boleh menyebabkan read endpoint gagal selama database masih tersedia.

SLO harus dilaporkan bersama cara pengukuran, jumlah request/job, durasi uji, dan keterbatasan environment.

## 12. Scaling dan availability

- Tambah replica `auto-tagging-worker` saat `analysis.auto-tagging.events` menumpuk.
- Tambah replica `theme-worker` secara independen untuk queue tema.
- Tambah replica `feed-api` saat Feed RPS meningkat; `feed-projector` dapat ditambah terpisah bila event lag meningkat.
- Tambah replica `search-api` atau `search-indexer` sesuai bottleneck query atau indexing.
- Identity, Profile, Poetry, dan Like juga dapat direplikasi karena tidak menyimpan session lokal.
- Redis dan database tetap perlu dipantau agar tidak menjadi bottleneck berikutnya.

Docker Compose pada satu laptop membuktikan containerization dan replica worker secara lokal, bukan High Availability lintas host. High Availability produksi memerlukan beberapa host/AZ, load balancer redundan, RabbitMQ cluster/managed broker, Redis replication/failover, database Multi-AZ/backup, dan deployment rolling.

## 13. Batasan MVP

- Theme Extraction menggunakan kamus kata tetap. Ini baseline yang dapat dijelaskan dan diuji, bukan semantic model.
- Search menggunakan `LIKE` pada search read model; untuk volume besar gunakan FULLTEXT/OpenSearch.
- Popular Feed hanya memberikan halaman pertama (top 20 default), karena urutan popular berubah ketika like berubah.
- Frontend menunjukkan status analisis secara polling melalui refresh Feed/My Poems, bukan push notification real-time.
- Notification Service, follow, bookmark, comment, report/moderation detail, dan ranking personal belum diimplementasikan dalam MVP.
