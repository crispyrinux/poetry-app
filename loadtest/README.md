# Load Test — Reliability & Failover

Stress test untuk situs live `http://54.159.29.182`, memakai [k6](https://k6.io/).
Fokus: beban baca (feed + search) dan verifikasi rate limit.

Hasil eksekusi terakhir ada di [`RESULTS.md`](RESULTS.md).

## Prasyarat

- **k6** — Windows: `winget install k6 --source winget`; Linux/macOS: lihat <https://k6.io/docs/get-started/installation/>
- **Node.js 18+** untuk `run.js` dan seluruh skrip `server-handoff/*.js`

```bash
k6 version
node --version
```

## Cara menjalankan

Dari root repo:

```bash
# semua skenario baca + rate limit (±3,5 menit)
node loadtest/run.js

# satu skenario (write-async dijalankan terpisah karena membuat data)
node loadtest/run.js --scenario smoke
node loadtest/run.js --scenario stress
node loadtest/run.js --scenario spike
node loadtest/run.js --scenario rate-limit
node loadtest/run.js --scenario write-async
```

Target lain atau threshold lain:

```bash
node loadtest/run.js --scenario stress --base-url http://localhost:8080 --p95 500
```

`run.js` mencari `k6` di `PATH`, variabel `K6_BIN`, atau lokasi instalasi Windows yang umum.
Summary JSON disimpan di `loadtest/results/` (di-ignore Git).

## Skenario

| File | Skenario | Beban | Durasi |
|---|---|---|---:|
| `smoke.js` | S1 | 1 VU, 1 iterasi, 8 endpoint | ±10 dtk |
| `stress_read.js` | S2/S3 | ramp 5→10→20→40→60 r/s | ±1 mnt 50 dtk |
| `spike.js` | S3b | lonjakan 1→30 r/s | 25 dtk |
| `rate_limit.js` | S4 | 20 r/s konstan | 60 dtk |
| `stress_write_async.js` | S5 | ramp 5→20 VU, 65% tulis + 35% like | ±1 mnt 40 dtk |
| `seed.js` | data | 1 VU, 60 puisi publik (bukan skenario uji) | ±1 mnt |

Mix beban baca: **90% feed/search (70% feed, 30% search) + 10% detail puisi/profil penulis**.
Skenario tulis: **65% buat puisi (poll analisis + cleanup), 35% like**.

`seed.js` adalah generator data massal, bukan skenario uji. **Jangan dijalankan
sebelum demo** karena menambah 60 puisi dan mengubah peringkat tab Populer. Untuk
data demo gunakan `python seed/seed.py all`.

## Threshold

| Metrik | Nilai |
|---|---|
| `http_req_failed` | < 1% |
| `http_req_duration` p95 | < 1500 ms (stress/rate-limit), < 2500 ms (spike) |
| `checks` | > 99% |
| `write_failed_rate` | < 1% |
| `analysis_completed_rate` | > 99% |
| `like_failed_rate` | < 1% |
| `http_req_duration{endpoint:create}` p95 | < 1500 ms |

**429 dihitung terpisah**, bukan error. Di atas 12 r/s, 429 memang respons yang diharapkan
kalau rate limit Nginx aktif. Kalau 429 tetap 0 sampai 60 r/s, berarti konfigurasi rate limit
di server berbeda dari `infra/nginx/default.conf` — itu temuan, bukan kegagalan tes.

## Membaca hasil

Lihat ringkasan k6 di terminal, lalu buka JSON:

```bash
node -e "console.log(JSON.stringify(require('./loadtest/results/<testid>-stress.json'), null, 2))"
```

Metrik penting:

- `http_req_duration` — p95/p99 latency.
- `rate_limited_429_rate` — persentase 429.
- `server_errors_5xx_rate` — persentase 5xx.
- `feed_duration` / `search_duration` — latency per jenis endpoint.
- `detail_duration` / `profile_duration` — latency endpoint detail dan profil.
- `analysis_wait_ms` / `analysis_completed_rate` — waktu tunggu dan tingkat keberhasilan analisis async.
- `write_failed_rate` / `like_failed_rate` — kegagalan tulis dan like.

## Catatan

- Tes dijalankan dari laptop, jadi latency yang diukur adalah **user-perceived latency**
  (termasuk RTT ±0,5 detik). Kalau dijalankan dari EC2 region yang sama, pakai `--p95 500`.
- Jangan menjalankan `stress`/`spike` bersamaan dengan demo atau `python seed/seed.py`.
- `loadtest/seed.js` hanya untuk menambah data uji beban; jangan dijalankan sebelum demo.
- Skenario failover (stop MySQL/Redis) tidak ada di folder ini karena butuh akses server.

## Tugas untuk teman yang memegang server

Untuk cek rate limit dan failover di server, lihat:

- [`server-handoff/README.md`](server-handoff/README.md) — instruksi lengkap.
- [`server-handoff/PESAN_UNTUK_TEMAN.md`](server-handoff/PESAN_UNTUK_TEMAN.md) — pesan singkat siap copy-paste.
- [`server-handoff/RESULTS_TEMPLATE.md`](server-handoff/RESULTS_TEMPLATE.md) — template hasil.

Skripnya:

```bash
node loadtest/server-handoff/server-check.js
node loadtest/server-handoff/failover-test.js redis --yes
node loadtest/server-handoff/failover-test.js mysql --yes
node loadtest/server-handoff/failover-test.js rabbitmq --yes
```
