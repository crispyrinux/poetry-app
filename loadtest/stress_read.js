import http from 'k6/http';
import { check } from 'k6';
import { Rate, Trend } from 'k6/metrics';
import { BASE_URL, TREND_STATS, pickPath, expectedStatuses } from './lib.js';

const P95_MS = Number(__ENV.SLO_P95_MS || 1500);

const rateLimited = new Rate('rate_limited_429_rate');
const serverErrors = new Rate('server_errors_5xx_rate');
const unexpectedErrors = new Rate('unexpected_errors_rate');
const feedDuration = new Trend('feed_duration', true);
const searchDuration = new Trend('search_duration', true);
const detailDuration = new Trend('detail_duration', true);
const profileDuration = new Trend('profile_duration', true);

export const options = {
  scenarios: {
    stress: {
      executor: 'ramping-arrival-rate',
      startRate: 5,
      timeUnit: '1s',
      preAllocatedVUs: 50,
      maxVUs: 200,
      stages: [
        { target: 5, duration: '20s' },
        { target: 10, duration: '20s' },
        { target: 20, duration: '20s' },
        { target: 40, duration: '20s' },
        { target: 60, duration: '20s' },
        { target: 0, duration: '10s' },
      ],
      tags: { scenario: 'stress_read' },
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    'http_req_duration{expected_response:true}': [`p(95)<${P95_MS}`],
    checks: ['rate>0.99'],
  },
  summaryTrendStats: TREND_STATS,
};

export function setup() {
  const res = http.get(`${BASE_URL}/api/feed?sort=latest&limit=20`, {
    tags: { endpoint: 'setup' },
  });
  if (res.status !== 200) {
    return { poemIds: [], authorIds: [] };
  }
  try {
    const items = JSON.parse(res.body).items || [];
    return {
      poemIds: items.map((item) => item.poem_id).filter(Boolean),
      authorIds: items.map((item) => item.author_id).filter(Boolean),
    };
  } catch (e) {
    return { poemIds: [], authorIds: [] };
  }
}

function expected(res) {
  return res.status === 200 || res.status === 429;
}

function tracked(res, kind) {
  rateLimited.add(res.status === 429);
  serverErrors.add(res.status >= 500);
  unexpectedErrors.add(!expected(res));

  if (kind === 'search') {
    searchDuration.add(res.timings.duration);
  } else if (kind === 'detail') {
    detailDuration.add(res.timings.duration);
  } else if (kind === 'profile') {
    profileDuration.add(res.timings.duration);
  } else {
    feedDuration.add(res.timings.duration);
  }
}

export default function (data) {
  const roll = Math.random();
  let res;
  let kind;

  if (roll < 0.9) {
    const picked = pickPath();
    kind = picked.kind;
    res = http.get(BASE_URL + picked.path, {
      tags: { endpoint: kind },
      responseCallback: expectedStatuses(),
    });
  } else if (roll < 0.97 && data.poemIds.length > 0) {
    kind = 'detail';
    const poemId = data.poemIds[Math.floor(Math.random() * data.poemIds.length)];
    res = http.get(`${BASE_URL}/api/feed/poems/${poemId}`, {
      tags: { endpoint: kind },
      responseCallback: expectedStatuses(),
    });
  } else if (data.authorIds.length > 0) {
    kind = 'profile';
    const authorId = data.authorIds[Math.floor(Math.random() * data.authorIds.length)];
    res = http.get(`${BASE_URL}/api/profiles/${authorId}`, {
      tags: { endpoint: kind },
      responseCallback: expectedStatuses(),
    });
  } else {
    const picked = pickPath();
    kind = picked.kind;
    res = http.get(BASE_URL + picked.path, {
      tags: { endpoint: kind },
      responseCallback: expectedStatuses(),
    });
  }

  tracked(res, kind);

  check(res, {
    'status 200 or 429': (r) => expected(r),
    'response body valid': (r) => {
      if (r.status === 429) {
        return true;
      }
      try {
        const body = JSON.parse(r.body);
        if (kind === 'feed' || kind === 'search') {
          return Array.isArray(body.items);
        }
        return typeof body === 'object' && body !== null;
      } catch (e) {
        return false;
      }
    },
  });
}
