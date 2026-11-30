import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE_URL = __ENV.BASE_URL || 'http://54.159.29.182';

export const options = {
  stages: [
    { duration: '15s', target: 10 },
    { duration: '25s', target: 25 },
    { duration: '25s', target: 40 },
    { duration: '15s', target: 0 },
  ],
  thresholds: {
    http_req_failed: ['rate<0.02'],
    http_req_duration: ['p(95)<800'],
  },
};

export function setup() {
  const credentials = [
    { username: 'loadtest_penulis1', password: 'PasswordKuat123!', display_name: 'Penulis Uji Satu' },
    { username: 'loadtest_penulis2', password: 'PasswordKuat123!', display_name: 'Penulis Uji Dua' },
  ];

  const tokens = [];
  for (const cred of credentials) {
    http.post(
      `${BASE_URL}/api/auth/register`,
      JSON.stringify(cred),
      { headers: { 'Content-Type': 'application/json' } }
    );
    const loginRes = http.post(
      `${BASE_URL}/api/auth/login`,
      JSON.stringify({ username: cred.username, password: cred.password }),
      { headers: { 'Content-Type': 'application/json' } }
    );
    if (loginRes.status === 200) {
      tokens.push(loginRes.json('access_token'));
    }
  }

  const feedRes = http.get(`${BASE_URL}/api/feed?sort=latest&limit=20`);
  const poemIds = feedRes.status === 200
    ? (feedRes.json('items') || []).map((item) => item.poem_id).filter(Boolean)
    : [];

  if (tokens.length === 0) {
    throw new Error('Gagal mendapatkan token JWT saat setup.');
  }
  return { tokens, poemIds };
}

export default function (data) {
  const token = data.tokens[(__VU + __ITER) % data.tokens.length];
  const headers = {
    'Content-Type': 'application/json',
    Authorization: `Bearer ${token}`,
  };

  if (Math.random() < 0.65) {
    const payload = JSON.stringify({
      title: `Uji Beban Asinkron VU${__VU}-${__ITER}`,
      content:
        'Angin senja membawa suara laut menuju dermaga sunyi, menuliskan rindu dan harapan pada lembar waktu yang terus berjalan.',
      visibility: 'PUBLIC',
    });

    const res = http.post(`${BASE_URL}/api/poems`, payload, {
      headers,
      tags: { endpoint: 'create_poem' },
    });
    check(res, {
      'create poem 201': (r) => r.status === 201,
      'tidak kena rate limit': (r) => r.status !== 429,
    });
  } else if (data.poemIds.length > 0) {
    const poemId = data.poemIds[Math.floor(Math.random() * data.poemIds.length)];
    const res = http.post(`${BASE_URL}/api/likes/${poemId}`, null, {
      headers: { Authorization: `Bearer ${token}` },
      tags: { endpoint: 'like_poem' },
    });
    check(res, {
      'like poem 200': (r) => r.status === 200,
    });
  }

  sleep(0.3);
}
