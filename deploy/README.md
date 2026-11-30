# Deploy ke VM

Panduan ini untuk satu VM Linux (AWS EC2, Hetzner, Oracle Cloud, atau VPS lain) dengan Docker Compose. Stack terdiri atas 26 container, jadi sediakan **RAM minimal 8 GB** dan **disk 40 GB**.

## 1. Spesifikasi yang disarankan

| Penyedia | Tipe | RAM | Perkiraan biaya |
|---|---|---|---|
| AWS EC2 | `t3.large` | 8 GB | ~$60/bulan |
| Hetzner | `CX32` | 8 GB | ~€4,5/bulan |
| Oracle Cloud | Always Free (ARM) | 24 GB | gratis |

Untuk AWS: gunakan **Elastic IP** agar alamat tidak berubah saat instance di-stop, dan buat Security Group dengan aturan masuk:

- `22` — hanya dari IP Anda
- `80` — `0.0.0.0/0`
- `443` — `0.0.0.0/0` (jika nanti memakai HTTPS)

Jangan membuka `3306`, `6379`, `5672`, `15672`, `9090`, atau `16686` ke publik.

## 2. Install Docker

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y ca-certificates curl gnupg git
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | \
  sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker "$USER" && newgrp docker
```

Jika RAM hanya 4 GB, tambahkan swap sebelum build:

```bash
sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

## 3. Ambil kode dan konfigurasi

```bash
git clone https://github.com/crispyrinux/poetry-app.git
cd poetry-app
cp deploy/.env.production.example .env
nano .env
```

Isi seluruh nilai `CHANGE_ME`. Membuat nilai acak:

```bash
openssl rand -hex 32      # JWT_SECRET
openssl rand -base64 24   # password MySQL / RabbitMQ / Grafana
```

## 4. Jalankan

```bash
docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml up -d --build
docker compose ps
```

Build pertama memakan waktu 15–25 menit. Override produksi mem-publish gateway di port **80**; binding `127.0.0.1:8080` dari file utama tetap ada tetapi hanya lokal.

## 5. Verifikasi

```bash
bash deploy/smoke-test.sh http://localhost
curl -s http://localhost/api/feed?limit=1
```

Dari browser: buka `http://<IP-publik>/`, lalu register, login, buat puisi, dan pastikan tag muncul beberapa detik kemudian.

Cek worker dan antrean:

```bash
docker compose logs --tail=100 auto-tagging-worker
docker compose logs --tail=100 feed-projector
```

Dashboard admin diakses lewat SSH tunnel, bukan dibuka ke internet:

```bash
ssh -L 15672:127.0.0.1:15672 -L 3000:127.0.0.1:3000 -L 9090:127.0.0.1:9090 user@<IP>
```

## 6. Operasional

```bash
sudo systemctl enable docker           # container ikut start saat reboot
bash deploy/backup-mysql.sh            # backup seluruh database
```

Jadwalkan backup harian lewat cron:

```cron
0 2 * * * cd /home/ubuntu/poetry-app && bash deploy/backup-mysql.sh >> /var/log/poetry-backup.log 2>&1
```

Tambahkan batas ukuran log agar disk tidak penuh:

```yaml
# tambahkan pada setiap service di deploy/docker-compose.prod.yml
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
```

## 7. Catatan penting

- **Tanpa domain, tidak ada HTTPS.** Refresh token akan lewat HTTP biasa. Untuk demo kelas masih dapat diterima, tetapi jangan dipakai untuk data nyata. Jika nanti ada domain (atau subdomain gratis seperti DuckDNS), tambahkan Caddy di depan Nginx lalu set `COOKIE_SECURE=true`.
- **Password MySQL dan RabbitMQ hanya diterapkan saat volume masih kosong.** Mengubah `.env` setelah stack pernah berjalan tidak mengubah kredensial di dalam container. Untuk mengulang dari nol: `docker compose down -v` (menghapus seluruh data).
- **Satu VM belum High Availability.** Replika API, replika database, dan failover otomatis baru ada di rancangan, belum di kode.
