import http from 'k6/http';
import { check, sleep } from 'k6';
import { Rate, Trend } from 'k6/metrics';
import { BASE_URL, TREND_STATS } from './lib.js';

const PASSWORD = 'LoadTest123!';
const RUN_ID = Date.now();
const USERNAME = `loadtest_write_${RUN_ID}`;
const EMAIL = `${USERNAME}@example.test`;

const writeDuration = new Trend('write_duration', true);
const analysisWait = new Trend('analysis_wait_ms', true);
const writeFailed = new Rate('write_failed_rate');
const analysisCompleted = new Rate('analysis_completed_rate');
const likeFailed = new Rate('like_failed_rate');

export const options = {
  scenarios: {
    writes: {
      executor: 'ramping-vus',
      startVUs: 0,
      stages: [
        { target: 5, duration: '20s' },
        { target: 10, duration: '30s' },
        { target: 20, duration: '30s' },
        { target: 0, duration: '10s' },
      ],
      gracefulRampDown: '10s',
      tags: { scenario: 'write_async' },
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    write_failed_rate: ['rate<0.01'],
    analysis_completed_rate: ['rate>0.99'],
    like_failed_rate: ['rate<0.01'],
    'http_req_duration{endpoint:create}': ['p(95)<1500'],
  },
  summaryTrendStats: TREND_STATS,
};

export function setup() {
  const register = http.post(
    `${BASE_URL}/api/auth/register`,
    JSON.stringify({
      username: USERNAME,
      password: PASSWORD,
      email: EMAIL,
      display_name: 'Load Test Writer',
    }),
    { headers: { 'Content-Type': 'application/json' }, tags: { endpoint: 'auth' } },
  );

  if (register.status !== 201 && register.status !== 409) {
    throw new Error(`Registrasi gagal (${register.status}): ${register.body}`);
  }

  const login = http.post(
    `${BASE_URL}/api/auth/login`,
    JSON.stringify({ username: USERNAME, password: PASSWORD }),
    { headers: { 'Content-Type': 'application/json' }, tags: { endpoint: 'auth' } },
  );

  if (login.status !== 200) {
    throw new Error(`Login gagal (${login.status}): ${login.body}`);
  }

  const feed = http.get(`${BASE_URL}/api/feed?sort=latest&limit=20`);
  let poemIds = [];
  if (feed.status === 200) {
    try {
      poemIds = (JSON.parse(feed.body).items || [])
        .map((item) => item.poem_id)
        .filter(Boolean);
    } catch (e) {
      poemIds = [];
    }
  }

  return { token: JSON.parse(login.body).access_token, poemIds };
}

function createPoem(headers) {
  const title = `Uji Tulis Async ${__VU}-${__ITER}-${Date.now()}`;
  const content =
    'Angin malam membawa cerita dari pelabuhan tua, menyimpan rindu pada ombak yang tak pernah pulang.';

  const created = http.post(
    `${BASE_URL}/api/poems`,
    JSON.stringify({ title, content, visibility: 'PUBLIC' }),
    { headers, tags: { endpoint: 'create' } },
  );
  writeDuration.add(created.timings.duration);

  const createdOk = check(created, {
    'create 201': (r) => r.status === 201,
    'create has poem_id': (r) => {
      try {
        return !!JSON.parse(r.body).poem.poem_id;
      } catch (e) {
        return false;
      }
    },
  });
  writeFailed.add(!createdOk);

  let poemId = null;
  try {
    poemId = JSON.parse(created.body).poem.poem_id;
  } catch (e) {
    poemId = null;
  }
  if (!poemId) {
    return;
  }

  const started = Date.now();
  let completed = false;
  for (let i = 0; i < 60; i++) {
    const res = http.get(`${BASE_URL}/api/poems/${poemId}`, {
      headers,
      tags: { endpoint: 'poll' },
    });
    if (res.status === 200) {
      try {
        const body = JSON.parse(res.body);
        if (body.analysis_status === 'COMPLETED') {
          completed = true;
          break;
        }
        if (body.analysis_status === 'FAILED') {
          break;
        }
      } catch (e) {
        // keep polling
      }
    }
    sleep(0.5);
  }

  analysisWait.add(Date.now() - started);
  analysisCompleted.add(completed);
  check(completed, { 'analysis completed': (v) => v === true });

  http.del(`${BASE_URL}/api/poems/${poemId}`, null, {
    headers,
    tags: { endpoint: 'cleanup' },
  });
}

export default function (data) {
  const headers = {
    'Content-Type': 'application/json',
    Authorization: `Bearer ${data.token}`,
  };

  if (Math.random() < 0.65) {
    createPoem(headers);
  } else if (data.poemIds.length > 0) {
    const poemId = data.poemIds[Math.floor(Math.random() * data.poemIds.length)];
    const res = http.post(`${BASE_URL}/api/likes/${poemId}`, null, {
      headers: { Authorization: `Bearer ${data.token}` },
      tags: { endpoint: 'like_poem' },
    });
    check(res, { 'like poem 200': (r) => r.status === 200 });
    likeFailed.add(res.status !== 200);
  }

  sleep(0.3);
}
