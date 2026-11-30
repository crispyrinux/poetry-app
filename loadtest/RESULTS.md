# Hasil Load Test — November–Desember 2026

Target: `http://54.159.29.182`
Alat: k6 v2.4.0, dijalankan dari laptop (termasuk RTT ±0,5 detik).

## Hasil setelah merge (1 Desember 2026)

Skrip `stress_read.js` dan `stress_write_async.js` sudah digabung: beban baca
5→60 r/s dengan 10% detail/profil, dan skenario tulis menambahkan like.

| Skenario | Beban | Request | p95 | p99 | Max | 429 | 5xx | Status |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Smoke | 1 VU, 8 endpoint | 8 | 2,08 s | — | 2,24 s | 0 | 0 | Lulus |
| Stress | ramp 5→60 r/s, 1m50s | 2.440 | 622 ms | 1,67 s | 4,38 s | 0 | 0 | Lulus |
| Write + async | ramp 5→20 VU, 1m30s | 1.017 | 1,53 s (all); 2,31 s (create) | — | 4,90 s | 0 | 0 | Threshold create gagal |

Catatan hasil merge:

- Stress: 2.439 iterasi, 10 dropped iterations (0,4%), checks 100%, 0 error.
- Write: 194 puisi dibuat, 93 like, analisis 100% `COMPLETED`, rata-rata tunggu 2,18 dtk.
- `http_req_duration{endpoint:create}` p95 = 2,31 dtk, melewati threshold 1,5 dtk.
  Ini temuan beban tulis 20 VU, bukan kegagalan request (0% failed).
- Rate limit masih 0×429 sampai 60 r/s.

Perintah: `node loadtest/run.js --scenario all --test-id final-demo` untuk runner.
Hasil di atas memakai `k6 run` dengan summary `post-merge-*.json`.

## Hasil historis (30 November 2026)

> Dibuat sebelum skrip digabung; beban baca 2→20 r/s dan write 2 VU × 2.
> Simpan sebagai pembanding, bukan bukti final.

## Ringkasan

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

Pada hasil 30 November, semua threshold lulus. Tidak ada 5xx, tidak ada request gagal.

## Temuan

1. **Rate limit 12 r/s tidak terpicu.**
   Pada 20 r/s (rate-limit) dan 30 r/s (spike), tidak ada satu pun 429.
   Artinya perilaku live tidak sesuai `infra/nginx/default.conf` yang menetapkan
   `rate=12r/s`. Kemungkinan config server berbeda atau ada lebih dari satu
   instance Nginx. Perlu dicek di server:

   ```bash
   docker compose ps
   docker compose exec nginx nginx -T | grep -n "limit_req"
   ```

2. **Ada outlier ±32–34 detik pada stress test.**
   p95 tetap 773 ms dan p99 1,1 detik, tetapi `max` mencapai 33,98 detik.
   Rinciannya: `http_req_waiting` max 4,0 detik (sisi server), sedangkan
   `http_req_receiving` max 33,7 detik (download body). Saat perintah manual
   diulang, muncul outlier serupa (31,9 dtk) di feed dan search. Pola ini
   menunjukkan stall di sisi penerimaan response/jaringan laptop, bukan
   pemrosesan server. p95/p99 tetap normal.

3. **Latency naik wajar saat beban naik.**
   Smoke 280 ms → stress 773 ms → rate-limit 927 ms. Tidak ada kegagalan,
   hanya antrean yang membuat p95 naik.

4. **Beban tulis 20 VU melewati SLO create.**
   Pada hasil merge 1 Desember, p95 `http_req_duration{endpoint:create}` = 2,31 dtk,
   di atas threshold 1,5 dtk. Tidak ada request gagal dan analisis tetap 100%
   `COMPLETED`, jadi ini masalah latency antrean tulis, bukan kegagalan fungsi.
   Perlu diturunkan VU atau disepakati ulang SLO create-nya.

5. **10 dropped iterations pada stress merge.**
   Dari 2.449 iterasi yang diminta, 10 (0,4%) tidak sempat dijalankan karena
   `maxVUs` tercapai di puncak 60 r/s. Threshold tetap lulus; angka ini dicatat
   sebagai batas kapasitas tester, bukan error server.

## Verifikasi perintah manual

Perintah persis seperti checklist juga sudah dijalankan:

```powershell
k6 run -e BASE_URL=http://54.159.29.182 loadtest/stress_read.js
```

Hasil: **1.440 request, p95 554,87 ms, p99 798,48 ms, 0 error, 0×429, 0×5xx**.
Semua threshold lulus.

## Bukti

File JSON ada di `loadtest/results/` (di-ignore Git):

```text
final-demo-smoke.json
final-demo-stress.json
final-demo-spike.json
final-demo-rate-limit.json
post-merge-smoke.json
post-merge-stress.json
post-merge-write.json
```

`friend-read-scaled.json` adalah hasil awal dari teman dan disimpan sebagai
referensi. Jangan dipakai sebagai bukti karena metadata threshold di file itu
tidak konsisten (mis. p95 1431 ms tetapi `p(95)<500` tertulis `true`).

Untuk submit, zip folder `loadtest/results/` secara manual.

## Catatan untuk demo

- Jalankan `smoke` dulu untuk memastikan semua endpoint hidup.
- `stress` memakan waktu ±1 menit 50 detik; siapkan narasi selama tes berjalan.
- `spike` hanya 25 detik dan paling terlihat untuk demo.
- Jangan menjalankan stress bersamaan dengan seeding atau demo interaktif.
- Skenario failover MySQL/Redis tidak termasuk di sini karena butuh akses server.
