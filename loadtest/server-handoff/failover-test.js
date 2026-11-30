#!/usr/bin/env node
'use strict';

// Guided failover test for the poetry-app deployment.
//
// Usage:
//   node loadtest/server-handoff/failover-test.js redis --yes
//   node loadtest/server-handoff/failover-test.js mysql --yes
//   node loadtest/server-handoff/failover-test.js rabbitmq --yes
//
// Without --yes the script only prints a warning.
//
// Optional environment variables:
//   REPO_ROOT=/path/ke/poetry-app
//   BASE_URL=http://127.0.0.1:8080
//   COMPOSE_CMD="docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml"

const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const VALID_TARGETS = ['redis', 'mysql', 'rabbitmq'];
const target = process.argv[2];
const confirm = process.argv[3];

if (!VALID_TARGETS.includes(target)) {
  console.log(`Gunakan: node ${process.argv[1]} redis|mysql|rabbitmq --yes`);
  process.exit(1);
}

if (confirm !== '--yes') {
  console.log(`PERINGATAN
- Tes ini akan menghentikan/mem-restart service: ${target}
- Situs live akan terganggu selama tes.
- Jangan jalankan saat demo atau jam ramai.
- Pastikan kamu siap menyalakannya lagi.

Jalankan ulang dengan:
  node ${process.argv[1]} ${target} --yes`);
  process.exit(0);
}

const ROOT = path.resolve(process.env.REPO_ROOT || path.join(__dirname, '..', '..'));
const BASE_URL = (process.env.BASE_URL || 'http://127.0.0.1:8080').replace(/\/+$/, '');
const STAMP = new Date().toISOString().replace(/[-:]/g, '').replace(/\.\d{3}Z$/, 'Z');
const OUT = path.join(ROOT, 'loadtest', 'server-handoff', 'handoff-results', STAMP);
const SUMMARY = path.join(OUT, 'summary.txt');

if (!fs.existsSync(ROOT)) {
  console.log(`Folder repo tidak ditemukan: ${ROOT}`);
  process.exit(1);
}
process.chdir(ROOT);
fs.mkdirSync(OUT, { recursive: true });

const summaryLines = [];
let serviceTouched = false;
let summaryWritten = false;

function say(message = '') {
  summaryLines.push(message);
  console.log(message);
}

function writeSummary() {
  if (summaryWritten) {
    return;
  }
  summaryWritten = true;
  fs.mkdirSync(OUT, { recursive: true });
  fs.writeFileSync(SUMMARY, `${summaryLines.join('\n')}\n`, 'utf8');
}

function run(cmd, args = [], options = {}) {
  const result = spawnSync(cmd, args, { cwd: ROOT, encoding: 'utf8', ...options });
  if (result.error) {
    return { ok: false, out: '', err: String(result.error), status: null };
  }
  return {
    ok: result.status === 0,
    out: result.stdout || '',
    err: result.stderr || '',
    status: result.status,
  };
}

function compose(args) {
  if (process.env.COMPOSE_CMD) {
    return run(`${process.env.COMPOSE_CMD} ${args.join(' ')}`, [], { shell: true });
  }
  return run('docker', ['compose', ...args]);
}

function composeText(args) {
  const result = compose(args);
  return `${result.out || ''}${result.err || ''}`;
}

function cleanup() {
  if (!serviceTouched) {
    return;
  }
  serviceTouched = false;
  say(`== Memulihkan ${target} ==`);
  const result = compose(['start', target]);
  if (result.out) {
    say(result.out.trimEnd());
  }
  if (result.err) {
    say(result.err.trimEnd());
  }
  writeSummary();
}

process.on('exit', cleanup);
process.on('SIGINT', () => {
  cleanup();
  process.exit(130);
});
process.on('SIGTERM', () => {
  cleanup();
  process.exit(143);
});

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function fetchStatus(url, timeoutMs) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(url, { signal: controller.signal });
    await response.arrayBuffer();
    return String(response.status);
  } catch (err) {
    return '000';
  } finally {
    clearTimeout(timer);
  }
}

function psSnapshot(label) {
  say(`== docker compose ps (${label}) ==`);
  const text = composeText(['ps']).trimEnd();
  say(text || '(docker compose ps gagal)');
  say();
}

async function waitHealthy(service, tries) {
  const attempts = tries || 30;
  for (let i = 1; i <= attempts; i++) {
    if (/healthy/i.test(composeText(['ps', service]))) {
      say(`${service} healthy setelah ${i * 2} detik`);
      return true;
    }
    await sleep(2000);
  }
  say(`${service} TIDAK healthy setelah ${attempts * 2} detik`);
  return false;
}

async function httpLoop(label, count, maxTimeSeconds, logPath) {
  fs.writeFileSync(logPath, '', 'utf8');
  say(`Menjalankan ${count} request (1/detik) — ${label}`);

  const counts = new Map();
  for (let i = 1; i <= count; i++) {
    const time = new Date().toISOString().slice(11, 19);
    const started = Date.now();
    const code = await fetchStatus(`${BASE_URL}/api/feed?sort=latest&limit=5`, maxTimeSeconds * 1000);
    const seconds = ((Date.now() - started) / 1000).toFixed(3);
    fs.appendFileSync(logPath, `${time} ${code} ${seconds}\n`, 'utf8');
    counts.set(code, (counts.get(code) || 0) + 1);
    await sleep(1000);
  }

  say(`== ${label} ==`);
  for (const [code, countValue] of [...counts.entries()].sort()) {
    say(`${String(countValue).padStart(4)} ${code}`);
  }
  say();
}

async function healthCheck() {
  say('== Health setelah restart ==');
  const started = Date.now();
  const code = await fetchStatus(`${BASE_URL}/health`, 10000);
  say(`health=${code} time=${((Date.now() - started) / 1000).toFixed(3)}s`);
  say();
}

async function main() {
  say(`== Waktu UTC: ${new Date().toISOString()}`);
  say(`== Target: ${target}`);
  say(`== Folder: ${ROOT}`);
  say(`== Compose: ${process.env.COMPOSE_CMD || 'docker compose'}`);
  say(`== BASE_URL: ${BASE_URL}`);
  say();

  if (target === 'redis') {
    psSnapshot('sebelum Redis');
    await httpLoop('B1 Redis baseline', 20, 10, path.join(OUT, 'B1-redis-before.log'));

    say('== Menghentikan Redis ==');
    serviceTouched = true;
    const stop = compose(['stop', 'redis']);
    if (stop.out) {
      say(stop.out.trimEnd());
    }
    if (stop.err) {
      say(stop.err.trimEnd());
    }
    await sleep(2000);

    await httpLoop('B1 Redis saat mati', 60, 10, path.join(OUT, 'B1-redis-during.log'));

    say('== Menghidupkan Redis ==');
    const start = compose(['start', 'redis']);
    if (start.out) {
      say(start.out.trimEnd());
    }
    if (start.err) {
      say(start.err.trimEnd());
    }
    const healthy = await waitHealthy('redis', 20);
    if (healthy) {
      serviceTouched = false;
    }
    psSnapshot('setelah Redis');
    await httpLoop('B1 Redis setelah hidup', 30, 10, path.join(OUT, 'B1-redis-after.log'));
  } else if (target === 'mysql') {
    psSnapshot('sebelum MySQL');
    await httpLoop('B2 MySQL baseline', 20, 10, path.join(OUT, 'B2-mysql-before.log'));

    say('== Menghentikan MySQL ==');
    serviceTouched = true;
    const stop = compose(['stop', 'mysql']);
    if (stop.out) {
      say(stop.out.trimEnd());
    }
    if (stop.err) {
      say(stop.err.trimEnd());
    }
    say('== Menunggu 35 detik (cache feed TTL 25 detik) ==');
    await sleep(35000);

    await httpLoop('B2 MySQL saat mati', 30, 8, path.join(OUT, 'B2-mysql-during.log'));

    say('== Menghidupkan MySQL ==');
    const start = compose(['start', 'mysql']);
    if (start.out) {
      say(start.out.trimEnd());
    }
    if (start.err) {
      say(start.err.trimEnd());
    }
    const healthy = await waitHealthy('mysql', 40);
    if (healthy) {
      serviceTouched = false;
    }
    psSnapshot('setelah MySQL');
    await httpLoop('B2 MySQL setelah hidup', 30, 10, path.join(OUT, 'B2-mysql-after.log'));
  } else {
    psSnapshot('sebelum RabbitMQ');

    const beforePath = path.join(OUT, 'B3-rabbitmq-queues-before.log');
    const beforeQueues = composeText(['exec', '-T', 'rabbitmq', 'rabbitmqctl', 'list_queues', 'name', 'messages', 'consumers']);
    fs.writeFileSync(beforePath, beforeQueues, 'utf8');
    say('== Queue sebelum restart ==');
    say(beforeQueues.trimEnd() || '(kosong)');
    say();

    say('== Restart RabbitMQ ==');
    serviceTouched = true;
    const restart = compose(['restart', 'rabbitmq']);
    if (restart.out) {
      say(restart.out.trimEnd());
    }
    if (restart.err) {
      say(restart.err.trimEnd());
    }
    const healthy = await waitHealthy('rabbitmq', 30);
    if (healthy) {
      serviceTouched = false;
    }
    psSnapshot('setelah RabbitMQ');

    const afterPath = path.join(OUT, 'B3-rabbitmq-queues-after.log');
    const afterQueues = composeText(['exec', '-T', 'rabbitmq', 'rabbitmqctl', 'list_queues', 'name', 'messages', 'consumers']);
    fs.writeFileSync(afterPath, afterQueues, 'utf8');
    say('== Queue sesudah restart ==');
    say(afterQueues.trimEnd() || '(kosong)');
    say();

    say('== Mount RabbitMQ ==');
    const rabbit = run('docker', ['ps', '-qf', 'name=rabbitmq']);
    const rabbitId = (rabbit.out || '').trim().split(/\s+/)[0];
    if (rabbitId) {
      const inspect = run('docker', [
        'inspect',
        '-f',
        '{{range .Mounts}}{{.Type}} {{.Source}} -> {{.Destination}}{{"\\n"}}{{end}}',
        rabbitId,
      ]);
      say(inspect.out.trim() || inspect.err.trim() || '(tidak ada mount)');
    } else {
      say('(container rabbitmq tidak ditemukan)');
    }
    say();

    await healthCheck();
  }

  writeSummary();
  say('');
  say(`Selesai. Hasil: ${OUT}`);
  say(`Kirim folder ini: ${OUT}`);
}

main().catch((err) => {
  say(`ERROR: ${err.stack || err}`);
  cleanup();
  writeSummary();
  process.exitCode = 1;
});
