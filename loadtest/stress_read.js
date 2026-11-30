import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE_URL = __ENV.BASE_URL || 'http://54.159.29.182';
const SEARCH_TERMS = ['senja', 'hujan', 'alam', 'rindu', 'laut', 'kota', 'malam', 'harapan'];

export const options = {
  stages: [
    { duration: '15s', target: 25 },
    { duration: '25s', target: 75 },
    { duration: '30s', target: 150 },
    { duration: '15s', target: 0 },
  ],
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<500'],
  },
};

export function setup() {
  const res = http.get(`${BASE_URL}/api/feed?sort=latest&limit=20`);
  if (res.status !== 200) {
    throw new Error(`Feed gagal diakses saat setup (status ${res.status})`);
  }
  const body = res.json();
  const items = body.items || [];
  const poemIds = items.map((item) => item.poem_id).filter(Boolean);
  const authorIds = items.map((item) => item.author_id).filter(Boolean);
  return { poemIds, authorIds };
}

export default function (data) {
  const roll = Math.random();

  if (roll < 0.40) {
    const res = http.get(`${BASE_URL}/api/feed?sort=latest&limit=20`, {
      tags: { endpoint: 'feed_latest' },
    });
    check(res, {
      'feed latest 200': (r) => r.status === 200,
      'tidak kena rate limit': (r) => r.status !== 429,
    });
  } else if (roll < 0.65) {
    const res = http.get(`${BASE_URL}/api/feed?sort=popular&limit=20`, {
      tags: { endpoint: 'feed_popular' },
    });
    check(res, {
      'feed popular 200': (r) => r.status === 200,
    });
  } else if (roll < 0.90) {
    const term = SEARCH_TERMS[Math.floor(Math.random() * SEARCH_TERMS.length)];
    const res = http.get(`${BASE_URL}/api/search?q=${encodeURIComponent(term)}&limit=20`, {
      tags: { endpoint: 'search' },
    });
    check(res, {
      'search 200': (r) => r.status === 200,
    });
  } else if (data.poemIds.length > 0) {
    const poemId = data.poemIds[Math.floor(Math.random() * data.poemIds.length)];
    const res = http.get(`${BASE_URL}/api/feed/poems/${poemId}`, {
      tags: { endpoint: 'poem_detail' },
    });
    check(res, {
      'detail poem 200': (r) => r.status === 200,
    });
  } else if (data.authorIds.length > 0) {
    const authorId = data.authorIds[Math.floor(Math.random() * data.authorIds.length)];
    const res = http.get(`${BASE_URL}/api/profiles/${authorId}`, {
      tags: { endpoint: 'public_profile' },
    });
    check(res, {
      'profile 200': (r) => r.status === 200,
    });
  }

  sleep(0.2);
}
