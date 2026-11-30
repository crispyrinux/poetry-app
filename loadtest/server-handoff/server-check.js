#!/usr/bin/env node
'use strict';

// Read-only checks for the poetry-app deployment.
// Usage:
//   node loadtest/server-handoff/server-check.js
//
// Optional environment variables:
//   REPO_ROOT=/path/ke/poetry-app
//   BASE_URL=http://127.0.0.1:8080
//   COMPOSE_CMD="docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml"
//
// This script does NOT stop or restart anything.

const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.resolve(process.env.REPO_ROOT || path.join(__dirname, '..', '..'));
const BASE_URL = (process.env.BASE_URL || 'http://127.0.0.1:8080').replace(/\/+$/, '');
const STAMP = new Date().toISOString().replace(/[-:]/g, '').replace(/\.\d{3}Z$/, 'Z');
const OUT = path.join(ROOT, 'loadtest', 'server-handoff', 'handoff-results', STAMP);
const LOG = path.join(OUT, 'A-readonly.log');

const lines = [];
let written = false;

function log(message = '') {
  lines.push(message);
  console.log(message);
}

function writeLog() {
  if (written) {
    return;
  }
  written = true;
  fs.mkdirSync(OUT, { recursive: true });
  fs.writeFileSync(LOG, `${lines.join('\n')}\n`, 'utf8');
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

function show(label, result, emptyMessage = '(tidak ada output)') {
  log(`== ${label}`);
  const out = (result.out || '').trimEnd();
  const err = (result.err || '').trimEnd();
  if (out) {
    log(out);
  }
  if (err) {
    log(err);
  }
  if (!out && !err) {
    log(emptyMessage);
  }
  log();
}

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

async function main() {
  if (!fs.existsSync(ROOT)) {
    throw new Error(`Folder repo tidak ditemukan: ${ROOT}`);
  }
  process.chdir(ROOT);
  fs.mkdirSync(OUT, { recursive: true });

  log(`== Waktu UTC: ${new Date().toISOString()}`);
  log(`== Folder: ${ROOT}`);
  log(`== Compose: ${process.env.COMPOSE_CMD || 'docker compose'}`);
  log(`== BASE_URL: ${BASE_URL}`);
  log();

  const git = run('git', ['rev-parse', 'HEAD']);
  if (git.ok) {
    log('== git rev-parse HEAD');
    log(git.out.trim());
  } else {
    log('== git rev-parse HEAD');
    log('(bukan git repo / gagal)');
  }
  log();

  show('docker compose ps', compose(['ps']), '(docker compose ps gagal)');

  log('== container nginx');
  const containers = run('docker', ['ps', '--format', '{{.Names}}  {{.Image}}  {{.Status}}']);
  const nginx = (containers.out || '')
    .split(/\r?\n/)
    .filter((line) => /nginx/i.test(line));
  log(nginx.length > 0 ? nginx.join('\n') : '(tidak ada container nginx terdeteksi)');
  log();

  log('== nginx limit_req');
  const nginxConfig = compose(['exec', '-T', 'nginx', 'nginx', '-T']);
  const configText = `${nginxConfig.out || ''}\n${nginxConfig.err || ''}`;
  const limitLines = configText
    .split(/\r?\n/)
    .map((line, index) => `${index + 1}:${line}`)
    .filter((line) => line.includes('limit_req'));
  log(limitLines.length > 0 ? limitLines.join('\n') : '(limit_req tidak ditemukan / exec gagal)');
  log();

  log('== RabbitMQ mounts');
  const rabbit = run('docker', ['ps', '-qf', 'name=rabbitmq']);
  const rabbitId = (rabbit.out || '').trim().split(/\s+/)[0];
  if (rabbitId) {
    const inspect = run('docker', [
      'inspect',
      '-f',
      '{{range .Mounts}}{{.Type}} {{.Source}} -> {{.Destination}}{{"\\n"}}{{end}}',
      rabbitId,
    ]);
    log(inspect.out.trim() || inspect.err.trim() || '(tidak ada mount)');
  } else {
    log('(container rabbitmq tidak ditemukan)');
  }
  log();

  log('== rate limit: 100 request, 30 paralel ==');
  const codes = new Map();
  for (let sent = 0; sent < 100; sent += 30) {
    const size = Math.min(30, 100 - sent);
    const batch = Array.from({ length: size }, () =>
      fetchStatus(`${BASE_URL}/api/feed?sort=latest&limit=1`, 5000),
    );
    const results = await Promise.all(batch);
    for (const code of results) {
      codes.set(code, (codes.get(code) || 0) + 1);
    }
    await sleep(100);
  }
  for (const [code, count] of [...codes.entries()].sort()) {
    log(`${String(count).padStart(4)} ${code}`);
  }
  log();

  log('== health');
  const started = Date.now();
  const healthCode = await fetchStatus(`${BASE_URL}/health`, 5000);
  log(`health=${healthCode} time=${((Date.now() - started) / 1000).toFixed(3)}s`);
  log();

  log('== selesai');
  writeLog();

  console.log('');
  console.log(`Hasil: ${LOG}`);
  console.log(`Kirim folder ini: ${OUT}`);
}

main().catch((err) => {
  log(`ERROR: ${err.stack || err}`);
  try {
    writeLog();
  } catch (writeErr) {
    console.error(writeErr);
  }
  process.exitCode = 1;
});
