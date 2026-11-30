# Tugas Testing Server — Reliability & Failover

Halo! Terima kasih sudah bantu. Tugas ini untuk mengumpulkan bukti reliability dari deployment di server ini. Kamu yang punya akses server; aku yang menjalankan load test dari laptop.

## Aturan aman

- **Jangan** jalankan `docker compose down -v`.
- **Jangan** ubah `.env` atau kredensial apa pun.
- **Jangan** jalankan saat demo atau jam ramai.
- Stop/start **satu service saja**, lalu hidupkan lagi.
- Kalau ada yang tidak pulih dalam 2 menit, kabari aku sebelum lanjut.

## Ringkasan tugas

| # | Tugas | Estimasi | Downtime |
|---|---|---|---|
| A | Cek read-only (rate limit, container, volume) | 5 menit | Tidak |
| B1 | Redis mati → feed harus tetap 200 | 3 menit | Ya, ±1 menit |
| B2 | MySQL mati → ukur error dan pemulihan | ±6 menit | Ya, ±2 menit |
| B3 | RabbitMQ restart → cek queue/DLQ hilang | 2 menit | Ya, ±30 detik |

Kalau waktumu terbatas, **kerjakan A dulu**. A saja sudah cukup untuk menjawab kenapa rate limit tidak terpicu.

## Persiapan

Butuh **Node.js 18+** dan Docker Compose di server:

```bash
node --version
docker compose version
```

Masuk ke folder deploy di server (folder yang ada `docker-compose.yml`):

```bash
cd /path/ke/poetry-app
ls docker-compose.yml
docker compose ps
```

Kalau `docker compose ps` kosong, coba dengan override produksi:

```bash
docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml ps
```

Folder `loadtest/server-handoff/` harus ada di dalam repo server. Kalau belum, copy folder itu ke:

```text
<repo-server>/loadtest/server-handoff/
```

Kalau foldernya diletakkan di tempat lain, set `REPO_ROOT` saat menjalankan skrip:

```bash
REPO_ROOT=/path/ke/poetry-app node /path/ke/server-handoff/server-check.js
```

---

## Tugas A — read-only

Jalankan:

```bash
node loadtest/server-handoff/server-check.js
```

Skrip ini **tidak menghentikan apa pun**. Isinya:

1. Commit yang sedang berjalan (`git rev-parse HEAD`).
2. `docker compose ps`.
3. Jumlah container Nginx.
4. Apakah `limit_req` ada di konfigurasi Nginx.
5. Apakah RabbitMQ punya named volume.
6. 100 request dengan 30 paralel untuk melihat apakah 429 muncul.
7. Cek `/health`.

Output tersimpan di:

```text
loadtest/server-handoff/handoff-results/<timestamp>/A-readonly.log
```

**Yang dikirim balik:** file `A-readonly.log` itu (atau isinya).

---

## Tugas B — uji failover

Jalankan **satu per satu**, jangan sekaligus. Setiap perintah akan menampilkan peringatan; tambahkan `--yes` untuk benar-benar menjalankan.

### B1 — Redis mati

```bash
node loadtest/server-handoff/failover-test.js redis --yes
```

Yang dilakukan:

1. Catat status sebelum.
2. 20 request selama 20 detik (baseline).
3. `docker compose stop redis`.
4. 60 request selama 60 detik (saat Redis mati).
5. `docker compose start redis`.
6. 30 request selama 30 detik (setelah hidup).

**Ekspektasi:** feed tetap **200** karena aplikasi fallback ke database. Kalau muncul 500, itu temuan.

### B2 — MySQL mati

```bash
node loadtest/server-handoff/failover-test.js mysql --yes
```

Yang dilakukan:

1. Baseline 20 detik.
2. `docker compose stop mysql`.
3. Tunggu 35 detik (cache feed TTL 25 detik).
4. 30 request (satu per detik, timeout 8 detik per request; bisa lebih lama kalau menggantung).
5. `docker compose start mysql`.
6. Tunggu MySQL sehat, lalu 30 request selama 30 detik (pemulihan).

**Ekspektasi:** setelah cache habis, feed bisa 500/503 atau menggantung sampai timeout. Setelah MySQL hidup, harus pulih ke 200.

### B3 — RabbitMQ restart

```bash
node loadtest/server-handoff/failover-test.js rabbitmq --yes
```

Yang dilakukan:

1. Catat daftar queue dan jumlah pesan sebelum restart.
2. `docker compose restart rabbitmq`.
3. Catat daftar queue dan jumlah pesan setelah restart.
4. Cek volume container.

**Ekspektasi:** queue dan isi DLQ **hilang** karena `docker-compose.yml` belum memasang named volume untuk RabbitMQ. Kalau hilang, itu temuan yang sudah diperkirakan, bukan kesalahanmu.

---

## Yang dikirim balik

Kirim folder hasil:

```text
loadtest/server-handoff/handoff-results/<timestamp>/
```

Isinya:

- `A-readonly.log`
- `B1-redis-*.log`
- `B2-mysql-*.log`
- `B3-rabbitmq-*.log`
- `summary.txt` (kalau ada)

Kalau lebih mudah, cukup paste isi `summary.txt` dan `A-readonly.log` ke chat.

Isi `RESULTS_TEMPLATE.md` kalau sempat; kalau tidak, log mentahnya sudah cukup.

---

## Kalau skrip tidak bisa jalan

Gunakan perintah manual di bawah.

### Cek read-only

```bash
docker compose ps
docker ps --format '{{.Names}}  {{.Image}}  {{.Status}}' | grep nginx
docker compose exec nginx nginx -T | grep -n "limit_req"
docker inspect -f '{{range .Mounts}}{{.Type}} {{.Source}} -> {{.Destination}}{{"\n"}}{{end}}' $(docker ps -qf name=rabbitmq)
```

### Tes rate limit

```bash
{
  for i in $(seq 1 100); do
    curl -s -o /dev/null -w "%{http_code}\n" "http://127.0.0.1:8080/api/feed?sort=latest&limit=1" &
    if [ $((i % 30)) -eq 0 ]; then
      wait
    fi
  done
  wait
} | sort | uniq -c
```

### Redis

```bash
docker compose stop redis
for i in $(seq 1 60); do
  curl -s -o /dev/null -w "%{http_code}\n" "http://127.0.0.1:8080/api/feed?sort=latest&limit=5"
  sleep 1
done | sort | uniq -c
docker compose start redis
```

### MySQL

```bash
docker compose stop mysql
sleep 35
for i in $(seq 1 30); do
  curl -s -o /dev/null --max-time 8 -w "%{http_code}\n" "http://127.0.0.1:8080/api/feed?sort=latest&limit=5"
  sleep 1
done | sort | uniq -c
docker compose start mysql
```

### RabbitMQ

```bash
docker compose exec rabbitmq rabbitmqctl list_queues name messages consumers
docker compose restart rabbitmq
docker compose exec rabbitmq rabbitmqctl list_queues name messages consumers
```

Sesuaikan `http://127.0.0.1:8080` kalau gateway di server memakai port lain.

---

## Catatan

- Uji ini memakai data live. Jangan dijalankan saat ada pengguna aktif kalau bisa.
- Jangan jalankan saat demo presentasi.
- Kalau ada error yang tidak dimengerti, screenshot saja; jangan coba `down -v`.
