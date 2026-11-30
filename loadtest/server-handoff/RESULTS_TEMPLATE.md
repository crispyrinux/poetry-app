# Template Hasil Testing Server

Isi bagian yang tersedia, lalu kirim bersama folder `handoff-results/`.

## Identitas

| Item | Nilai |
|---|---|
| Tanggal (UTC) | |
| Commit (`git rev-parse HEAD`) | |
| Compose command | |
| Jumlah container Nginx | |
| `limit_req` ditemukan? | ya / tidak |
| RabbitMQ punya named volume? | ya / tidak |

## A - Read-only

| Pemeriksaan | Hasil |
|---|---|
| `docker compose ps` | |
| Nginx `limit_req` | |
| 100 request cepat: 200 / 429 / 5xx | |
| `/health` | |

## B1 - Redis mati

| Fase | 200 | 429 | 5xx | 000 / timeout | Catatan |
|---|---:|---:|---:|---:|---|
| Sebelum (20 dtk) | | | | | |
| Saat mati (60 dtk) | | | | | |
| Setelah hidup (30 dtk) | | | | | |

Waktu stop:
Waktu start:
Catatan:

## B2 - MySQL mati

| Fase | 200 | 429 | 5xx | 000 / timeout | Catatan |
|---|---:|---:|---:|---:|---|
| Sebelum (20 dtk) | | | | | |
| Saat mati (30 dtk) | | | | | |
| Setelah hidup (30 dtk) | | | | | |

Waktu stop:
Waktu start:
Catatan:

## B3 - RabbitMQ restart

| Item | Sebelum | Sesudah |
|---|---|---|
| Jumlah queue | | |
| Total pesan | | |
| Total consumer | | |
| Mount/volume | | |

Catatan:

## File yang dikirim

- [ ] `A-readonly.log`
- [ ] `B1-redis-before.log`
- [ ] `B1-redis-during.log`
- [ ] `B1-redis-after.log`
- [ ] `B2-mysql-before.log`
- [ ] `B2-mysql-during.log`
- [ ] `B2-mysql-after.log`
- [ ] `B3-rabbitmq-queues-before.log`
- [ ] `B3-rabbitmq-queues-after.log`
- [ ] `summary.txt`
