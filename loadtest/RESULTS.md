# Hasil Load Test — November–Desember 2026

Target: `http://54.159.29.182`
Alat: k6 v2.4.0, dijalankan dari laptop (termasuk RTT ±0,5 detik).

## Hasil final setelah merge (1 Desember 2026)

Skrip `stress_read.js` dan `stress_write_async.js` sudah digabung: beban baca
5→60 r/s dengan 10% detail/profil, dan skenario tulis menambahkan like.

Hasil utama memakai test id `final-merge-r2`. Pada run ini semua request berhasil:
tidak ada 429, tidak ada 5xx, dan checks 100%.

| Skenario | Beban | Request | p95 | p99 | Max | 429 | 5xx | Status |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Smoke | 1 VU, 8 endpoint | 8 | 3,07 s | — | 3,24 s | 0 | 0 | Lulus* |
| Stress | ramp 5→60 r/s, 1m50s | 2.327 | 5,25 s | 9,06 s | 27,96 s | 0 | 0 | p95 gagal |
| Spike | 1→30 r/s, 25s | 601 | 588 ms | 3,22 s | 4,56 s | 0 | 0 | Lulus |
| Rate limit | 20 r/s, 60s | 1.201 | 547 ms | 761 ms | 1,27 s | 0 | 0 | Lulus |
| Write + async | ramp 5→20 VU, 1m30s | 948 | 2,00 s (all); 2,15 s (create) | 4,71 s | 5,38 s | 0 | 0 | Threshold create gagal |

\* Smoke tidak punya threshold p95; lulus dari `checks` dan 0 error.

Catatan hasil final:

- Stress: 2.326 iterasi, **123 dropped iterations** (0,94/dtk), checks 100%,
  0 error, 0×429, 0×5xx. p95 5,25 dtk melewati SLO 1,5 dtk; ini antrean latency,
  bukan kegagalan request.
- Spike: 601 request, 1 dropped iteration, checks 100%.
- Rate limit: 1.201 request, 0×429. Rate limit 12 r/s tidak terpicu sampai 60 r/s.
- Write: 175 puisi dibuat, 107 like, analisis 100% `COMPLETED`, rata-rata tunggu
  2,63 dtk. p95 create 2,15 dtk melewati threshold 1,5 dtk.
- Perintah:
  `node loadtest/run.js --test-id final-merge-r2` lalu
  `node loadtest/run.js --scenario write-async --test-id final-merge-r2`.

## Variabilitas lingkungan live

| Run | Stress p95 | Error | Catatan |
|---|---:|---:|---|
| `post-merge-stress` | 622 ms | 0 | Lulus SLO |
| `final-merge-stress` | 3,53 s | 4,75% | Timeout/`000`, 0×5xx; indikasi jaringan |
| `final-merge-r2-stress` | 5,25 s | 0 | 0×5xx, checks 100%; latency antrean |

Angka final memakai `final-merge-r2` karena semua request berhasil. Selisih ini
menunjukkan latency live bervariasi; untuk angka yang lebih stabil, jalankan dari
EC2 region yang sama atau ulangi beberapa kali.

## Hasil historis (30 November 2026)

> Dibuat sebelum skrip digabung; beban baca 2→20 r/s dan write 2 VU × 2.
> Simpan sebagai pembanding, bukan bukti final.

| Skenario | Beban | Request | p95 | p99 | Max | 429 | 5xx | Status |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Smoke | 1 VU, 8 endpoint | 8 | 280 ms | — | 282 ms | 0 | 0 | Lulus |
| Stress | ramp 2→20 r/s, 2m45s | 1.439 | 773 ms | 1.100 ms | 33.980 ms | 0 | 0 | Lulus |
| Spike | 1→30 r/s, 25s | 602 | 546 ms | 581 ms | 833 ms | 0 | 0 | Lulus |
| Rate limit | 20 r/s, 60s | 1.201 | 927 ms | 1.698 ms | 3.528 ms | 0 | 0 | Lulus |
| Write + async | 2 VU × 2 iterasi | 38 | 406 ms (write) | — | — | 0 | 0 | Lulus |

Untuk write + async: 4 puisi dibuat, 4/4 analisis `COMPLETED`, waktu tunggu analisis
rata-rata **5,1 detik** (min 2,6 dtk, max 7,6 dtk), lalu puisi dihapus kembali.

Threshold yang dipakai:

- `http_req_failed < 1%`
- `p95 < 1500 ms` untuk stress/rate-limit, `< 2500 ms` untuk spike
- `checks > 99%`
- `http_req_duration{endpoint:create}` p95 < 1500 ms

Pada hasil 30 November, semua threshold lulus. Tidak ada 5xx, tidak ada request gagal.

## Temuan

1. **Rate limit 12 r/s tidak terpicu.**
   Tidak ada satu pun 429 pada 20 r/s, 30 r/s (spike), maupun 60 r/s (stress).
   Artinya perilaku live tidak sesuai `infra/nginx/default.conf` yang menetapkan
   `rate=12r/s`. Kemungkinan config server berbeda atau ada lebih dari satu
   instance Nginx. Perlu dicek di server:

   ```bash
   docker compose ps
   docker compose exec nginx nginx -T | grep -n "limit_req"
   ```

2. **Stress 60 r/s melewati SLO latency.**
   p95 5,25 dtk, p99 9,06 dtk, max 27,96 dtk, tetapi 0 error dan checks 100%.
   Artinya sistem masih merespons, tetapi antrean di puncak beban tidak memenuhi
   SLO 1,5 dtk. Ada 123 dropped iterations karena `maxVUs` tercapai.

3. **Write 20 VU melewati SLO create.**
   p95 `http_req_duration{endpoint:create}` = 2,15 dtk, di atas threshold 1,5 dtk.
   Tidak ada request gagal dan analisis tetap 100% `COMPLETED`, jadi ini masalah
   latency antrean tulis, bukan kegagalan fungsi. Perlu diturunkan VU atau
   disepakati ulang SLO create-nya.

4. **Spike dan rate limit tetap lulus.**
   Spike p95 588 ms (target 2,5 dtk) dan rate limit p95 547 ms (target 1,5 dtk),
   keduanya 0 error.

5. **Latency live bervariasi.**
   Run `post-merge-stress` mencatat p95 622 ms, sedangkan `final-merge-r2`
   mencatat p95 5,25 dtk tanpa error. Pada 30 November pernah muncul outlier
   32–34 dtk di `http_req_receiving` yang mengarah ke jaringan laptop, bukan
   pemrosesan server. Angka final sebaiknya dibaca bersama variabilitas ini.

## Verifikasi perintah manual (30 November 2026)

Perintah persis seperti checklist juga sudah dijalankan:

```powershell
k6 run -e BASE_URL=http://54.159.29.182 loadtest/stress_read.js
```

Hasil: **1.440 request, p95 554,87 ms, p99 798,48 ms, 0 error, 0×429, 0×5xx**.
Semua threshold lulus pada skrip versi saat itu.

## Bukti

File JSON ada di `loadtest/results/` (di-ignore Git):

```text
final-merge-r2-smoke.json
final-merge-r2-stress.json
final-merge-r2-spike.json
final-merge-r2-rate-limit.json
final-merge-r2-write-async.json
post-merge-stress.json      # pembanding variabilitas
final-demo-*.json           # historis 30 November
```

`friend-read-scaled.json` adalah hasil awal dari teman dan disimpan sebagai
referensi. Jangan dipakai sebagai bukti karena metadata threshold di file itu
tidak konsisten (mis. p95 1431 ms tetapi `p(95)<500` tertulis `true`).

Untuk submit, zip folder `loadtest/results/` secara manual.

## Catatan untuk demo

- Jalankan `smoke` dulu untuk memastikan semua endpoint hidup.
- `stress` memakan waktu ±1 menit 50 detik; pada 60 r/s p95 bisa melewati SLO.
  Jangan klaim semua lulus tanpa menjalankan ulang.
- `spike` hanya 25 detik dan paling aman untuk ditampilkan.
- Jangan menjalankan stress bersamaan dengan seeding atau demo interaktif.
- Skenario failover MySQL/Redis tidak termasuk di sini karena butuh akses server.
