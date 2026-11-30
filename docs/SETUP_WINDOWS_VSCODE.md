# Setup Windows + VS Code

Panduan ini untuk menjalankan seluruh Social Poetry Platform secara lokal. AWS tidak wajib untuk development awal.

## 1. Aplikasi yang perlu dipasang

1. **Git for Windows** — mengambil repository dan mengirim perubahan ke GitHub.
2. **Visual Studio Code** — editor kode.
3. **Docker Desktop** — menjalankan container Docker dan Docker Compose.
4. **WSL 2** — backend Linux yang direkomendasikan Docker Desktop di Windows.

Link resmi:
- Git: https://git-scm.com/downloads
- VS Code: https://code.visualstudio.com/
- Docker Desktop: https://www.docker.com/products/docker-desktop/
- WSL: https://learn.microsoft.com/windows/wsl/install

Setelah WSL terpasang, buka PowerShell sebagai Administrator bila diperlukan:

```powershell
wsl --install
wsl --update
```

Restart Windows jika diminta. Buka Docker Desktop dan tunggu sampai Docker Engine berjalan.

Cek instalasi:

```powershell
git --version
docker --version
docker compose version
```

Python lokal tidak wajib karena runtime Python berada di container. Python 3.12 digunakan di Docker image.

## 2. Ambil repository kelompok

Buka PowerShell pada folder tempat menyimpan project:

```powershell
git clone https://github.com/rafaellmahardika/TugasKelompok-Scalable.git
cd TugasKelompok-Scalable
```

Buat branch integrasi agar `main` tidak langsung diubah:

```powershell
git checkout -b feature/social-poetry-microservices
```

## 3. Masukkan overlay ke root repository

Ekstrak ZIP `Social_Poetry_Platform_Microservices_Overlay.zip`. Salin isi folder overlay ke root `TugasKelompok-Scalable`, sehingga struktur akhirnya berisi:

```text
TugasKelompok-Scalable/
├── database/                 # file lama Tugas 1, tetap ada
├── lambda/                   # file lama Tugas 1, tetap ada
├── latar1.jpeg ...           # file lama, tetap ada
├── index.html                # frontend legacy, tidak ditimpa
├── server.php                # backend legacy, tidak ditimpa
├── common/
├── services/
├── frontend/
├── infra/
├── docs/
├── docker-compose.yml
├── requirements.txt
├── .dockerignore
├── .env.example
└── README_MICROSERVICES.md
```

Overlay tidak menimpa `index.html`, `server.php`, `lambda/`, `database/schema.sql`, atau `AWS_DEPLOYMENT.md` dari Tugas 1. Docker stack baru menyajikan UI dari folder `frontend/` melalui Nginx.

Tambahkan aturan Python dari `.gitignore.additions` ke `.gitignore` lama agar virtual environment, bytecode, cache test, dan log tidak ikut di-commit. Di PowerShell, periksa dulu isi `.gitignore.additions`, lalu tambahkan dengan:

```powershell
Get-Content .gitignore.additions | Add-Content .gitignore
```

Jalankan perintah ini satu kali saja. `.env` sudah diabaikan oleh `.gitignore` lama.

## 4. Buat konfigurasi `.env`

Pada root repository:

```powershell
Copy-Item .env.example .env
```

File `.env.example` berisi credential development lokal. Compose mengaktifkan tracing OTLP ke Jaeger melalui `OTEL_SDK_DISABLED=false`. Untuk unit test di host tanpa Jaeger, set `OTEL_SDK_DISABLED=true` pada terminal test agar exporter tidak mencoba mengirim trace. Untuk demonstrasi lokal, biarkan default. Jangan gunakan password default tersebut pada server publik.

Untuk deployment HTTPS, ubah:

```env
COOKIE_SECURE=true
```

Untuk development `http://localhost`, biarkan `COOKIE_SECURE=false` agar refresh cookie dapat digunakan melalui HTTP lokal.

## 5. Bangun dan jalankan seluruh sistem

Pastikan Docker Desktop aktif. Dari root repository:

```powershell
docker compose config
```

Jika konfigurasi valid, build dan jalankan:

```powershell
docker compose up --build -d
```

Build pertama dapat memakan waktu karena image Python dan dependency harus diunduh. Periksa status:

```powershell
docker compose ps
```

Lihat log seluruh layanan:

```powershell
docker compose logs -f
```

Lihat log service tertentu:

```powershell
docker compose logs -f auto-tagging-worker
```

Jika container sudah sehat/berjalan, buka:

- Website: http://localhost:8080
- RabbitMQ Management: http://localhost:15672
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000
- Jaeger: http://localhost:16686

Credential development RabbitMQ dan Grafana terdapat di `.env.example`.

## 6. Uji alur aplikasi

1. Buka `http://localhost:8080`.
2. Klik **Masuk** lalu pilih **Daftar**.
3. Buat username, nama tampilan, password, dan email opsional.
4. Setelah login, tulis puisi dengan judul dan isi minimal 10 karakter.
5. Pilih `PUBLIC` agar puisi masuk Explore, atau `PRIVATE` agar hanya terlihat di My Poems.
6. Klik **Publikasikan puisi**. Response harus segera menyatakan puisi tersimpan dan analisis berjalan.
7. Tunggu worker Auto-tagging dan Theme Extraction memproses event. Refresh feed/My Poems untuk melihat tag dan tema.
8. Login dari akun kedua (bisa browser Incognito) untuk melihat feed, membuka profil penulis, search, dan memberi like.
9. Ubah puisi, ubah visibility ke PRIVATE, lalu hapus. Periksa bahwa event proyeksi menghapus karya dari feed/search publik.

## 7. Uji event dan worker

Periksa RabbitMQ queue di Management UI. Queue penting:
- `analysis.auto-tagging.events`
- `analysis.theme-extraction.events`
- `feed.projection.events`
- `search.index.events`
- `poetry.analysis-status.events`

Untuk memeriksa log:

```powershell
docker compose logs -f poetry-outbox auto-tagging-worker auto-tagging-outbox theme-worker theme-outbox feed-projector search-indexer
```

Untuk menambah Auto-tagging Worker pada development:

```powershell
docker compose up -d --scale auto-tagging-worker=3
```

Perintah ini menambah replica worker lokal yang membaca queue sama. Pastikan tidak ada `container_name` tetap atau port host per replica. Worker/outbox tetap terpisah: scale worker, bukan outbox publisher.

API read service juga dapat direplikasi di belakang Nginx: `docker compose up -d --scale feed-api=2` atau `docker compose up -d --scale search-api=2`. Nginx memakai Docker DNS resolver untuk memperbarui daftar IP replica. Scaling ini tetap berada pada satu host development.

## 8. Restart, rebuild, dan reset data

Restart semua service:

```powershell
docker compose restart
```

Build ulang setelah mengubah kode:

```powershell
docker compose up --build -d
```

Hentikan stack tanpa menghapus database:

```powershell
docker compose down
```

Reset database, queue, dan data lokal (PERMANEN):

```powershell
docker compose down -v
```

Jalankan ulang setelah reset:

```powershell
docker compose up --build -d
```

Gunakan reset volume hanya untuk data development yang boleh dihapus. Jangan menjalankannya pada data penting.

## 9. Masalah umum

### Port 8080 / 3000 / 9090 / 15672 sudah digunakan

Tutup aplikasi yang menggunakan port tersebut atau ubah bagian `ports` di `docker-compose.yml`. Default port binding hanya pada `127.0.0.1`.

### Docker Engine belum hidup

Buka Docker Desktop, periksa status WSL 2, lalu coba:

```powershell
wsl --status
docker info
```

### Container gagal karena database belum siap

Lihat:

```powershell
docker compose logs mysql
```

Service memiliki `depends_on` dengan health condition, tetapi error pertama kali tetap perlu diperiksa dari log.

### UI muncul tetapi feed kosong

Feed baru muncul setelah `poem.created` dipublikasikan dan Feed Projector memprosesnya. Periksa `poetry-outbox`, `rabbitmq`, dan `feed-projector`.

### Puisi tersimpan tetapi tag belum muncul

Periksa `auto-tagging-worker`, `auto-tagging-outbox`, `theme-worker`, `theme-outbox`, dan queue masing-masing. Pesan yang gagal berkali-kali dapat dilihat di DLQ.

### Profil belum tersedia sesaat setelah register

Profil dibuat melalui event `user.registered`, sehingga ada jeda eventual consistency singkat. Coba refresh halaman profil setelah event diproses.

### Setelah perubahan model database terjadi error kolom tidak ditemukan

`create_all()` membuat tabel yang belum ada, tetapi bukan alat migrasi perubahan kolom yang lengkap. Untuk reset development, gunakan `docker compose down -v`, lalu `up --build`. Jika data perlu dipertahankan, buat migration SQL/Alembic yang sesuai sebelum deploy.

## 10. Jalankan unit test dan cek konfigurasi

Opsional untuk pengujian di host lokal: instal Python 3.12 dan jalankan dari root repository:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt -r requirements-auto-tagging.txt
python -m pytest -q
```

Jika PowerShell memblokir aktivasi environment, gunakan `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` atau jalankan `.venv\Scripts\python.exe -m pytest -q`.

Skenario end-to-end, failure test, scaling test, dan target SLO ada di [`TEST_PLAN_SLO.md`](TEST_PLAN_SLO.md).

## 11. Commit ke GitHub

Setelah lokal sudah diuji:

```powershell
git status
git add common services frontend infra docs docker-compose.yml requirements.txt .env.example .dockerignore README_MICROSERVICES.md
git commit -m "feat: add social poetry microservices platform"
git push -u origin feature/social-poetry-microservices
```

Buat Pull Request ke `main`. Jangan commit `.env`, password lokal, access key AWS, file `.pem`, atau backup database.
