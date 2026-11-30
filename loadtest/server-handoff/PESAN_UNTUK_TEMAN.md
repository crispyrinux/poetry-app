# Pesan Singkat untuk Teman

Copy-paste ini ke chat:

---

Halo, tolong bantu testing server `54.159.29.182` untuk laporan Reliability & Failover. Aku sudah selesai load test dari laptop; sekarang butuh bukti dari sisi server.

**Jangan** jalankan `docker compose down -v`, jangan ubah `.env`, dan jangan lakukan saat demo atau jam ramai.

**Prasyarat:** Node.js 18+ (`node --version`).

**Langkah cepat:**

1. Masuk ke folder deploy:
   ```bash
   cd /path/ke/poetry-app
   ```

2. Jalankan cek read-only (tidak menghentikan apa pun):
   ```bash
   node loadtest/server-handoff/server-check.js
   ```

3. Kirim folder hasilnya:
   ```text
   loadtest/server-handoff/handoff-results/<timestamp>/
   ```

4. Kalau sempat, lanjut uji failover satu per satu:
   ```bash
   node loadtest/server-handoff/failover-test.js redis --yes
   node loadtest/server-handoff/failover-test.js mysql --yes
   node loadtest/server-handoff/failover-test.js rabbitmq --yes
   ```

5. Isi `RESULTS_TEMPLATE.md` kalau sempat. Kalau tidak, kirim log mentahnya saja.

Detail lengkap ada di `loadtest/server-handoff/README.md`. Kalau ada yang tidak pulih dalam 2 menit, kabari aku dulu.

---
