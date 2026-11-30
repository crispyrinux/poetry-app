#!/usr/bin/env node
'use strict';

// Cross-platform runner for the k6 load-test scenarios.
// Usage: node loadtest/run.js [--scenario all|smoke|stress|spike|rate-limit|write-async]
//                             [--base-url URL] [--test-id ID] [--p95 MS]

const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const DEFAULT_BASE_URL = 'http://54.159.29.182';
const SCENARIOS = {
  smoke: 'smoke.js',
  stress: 'stress_read.js',
  spike: 'spike.js',
  'rate-limit': 'rate_limit.js',
  'write-async': 'stress_write_async.js',
};

function stamp() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}-${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}`;
}

function usage() {
  console.log(`Gunakan: node loadtest/run.js [opsi]

Opsi:
  --scenario, -s   all | smoke | stress | spike | rate-limit | write-async (default: all)
  --base-url       URL target (default: ${DEFAULT_BASE_URL})
  --test-id        Prefix nama file hasil (default: timestamp)
  --p95            Threshold p95 dalam ms (default: 1500)
  --help, -h       Tampilkan bantuan`);
}

function parseArgs(argv) {
  const opts = {
    scenario: 'all',
    baseUrl: process.env.BASE_URL || DEFAULT_BASE_URL,
    testId: '',
    p95: 1500,
  };

  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    const next = () => {
      if (i + 1 >= argv.length) {
        throw new Error(`${arg} membutuhkan nilai`);
      }
      return argv[++i];
    };

    switch (arg) {
      case '--scenario':
      case '-s':
        opts.scenario = next();
        break;
      case '--base-url':
        opts.baseUrl = next();
        break;
      case '--test-id':
        opts.testId = next();
        break;
      case '--p95':
        opts.p95 = Number(next());
        break;
      case '--help':
      case '-h':
        usage();
        process.exit(0);
        break;
      default:
        throw new Error(`Argumen tidak dikenal: ${arg}`);
    }
  }

  if (opts.scenario !== 'all' && !SCENARIOS[opts.scenario]) {
    throw new Error(`Skenario tidak dikenal: ${opts.scenario}`);
  }
  if (!Number.isFinite(opts.p95) || opts.p95 <= 0) {
    throw new Error('Nilai --p95 harus angka positif');
  }

  return opts;
}

function findK6() {
  const candidates = [];
  if (process.env.K6_BIN) {
    candidates.push(process.env.K6_BIN);
  }
  candidates.push('k6');

  if (process.platform === 'win32') {
    candidates.push(path.join(process.env.ProgramFiles || 'C:\\Program Files', 'k6', 'k6.exe'));
    candidates.push(path.join(process.env.LOCALAPPDATA || '', 'Microsoft', 'WinGet', 'Links', 'k6.exe'));
  } else {
    candidates.push('/usr/local/bin/k6', '/usr/bin/k6', '/snap/bin/k6');
  }

  for (const candidate of candidates) {
    if (candidate === 'k6') {
      const probe = spawnSync('k6', ['version'], { stdio: 'ignore' });
      if (!probe.error && probe.status === 0) {
        return 'k6';
      }
    } else if (fs.existsSync(candidate)) {
      return candidate;
    }
  }

  throw new Error('k6 tidak ditemukan. Install dulu: winget install k6 --source winget (Windows) atau lihat https://k6.io/docs/get-started/installation/');
}

function main() {
  const opts = parseArgs(process.argv.slice(2));
  const k6 = findK6();
  const resultsDir = path.join(__dirname, 'results');
  fs.mkdirSync(resultsDir, { recursive: true });

  const testId = (opts.testId || stamp()).replace(/[^A-Za-z0-9._-]/g, '-');
  const selected = opts.scenario === 'all'
    ? ['smoke', 'stress', 'spike', 'rate-limit']
    : [opts.scenario];

  const failed = [];

  console.log(`target : ${opts.baseUrl}`);
  console.log(`test id: ${testId}`);
  console.log(`hasil  : ${resultsDir}`);

  for (const name of selected) {
    const script = path.join(__dirname, SCENARIOS[name]);
    const out = path.join(resultsDir, `${testId}-${name}.json`);
    const p95 = name === 'spike' ? Math.max(opts.p95, 2500) : opts.p95;

    console.log('');
    console.log(`=== ${name} ===`);
    console.log(`script : ${script}`);
    console.log(`output : ${out}`);
    console.log('');

    const result = spawnSync(
      k6,
      ['run', `--summary-export=${out}`, script],
      {
        stdio: 'inherit',
        env: {
          ...process.env,
          BASE_URL: opts.baseUrl,
          TEST_ID: testId,
          SLO_P95_MS: String(p95),
        },
      },
    );

    if (result.error || result.status !== 0) {
      const reason = result.error ? result.error.message : `exit ${result.status}`;
      failed.push(`${name} (${reason})`);
      console.warn(`\n${name} selesai dengan masalah: ${reason}. Cek threshold di summary.`);
    }
  }

  console.log('');
  if (failed.length === 0) {
    console.log('Semua skenario selesai tanpa threshold failure.');
  } else {
    console.warn(`Skenario bermasalah: ${failed.join(', ')}`);
    process.exitCode = 1;
  }
  console.log(`Summary JSON: ${resultsDir}`);
}

try {
  main();
} catch (err) {
  console.error(`Error: ${err.message}`);
  process.exitCode = 1;
}
