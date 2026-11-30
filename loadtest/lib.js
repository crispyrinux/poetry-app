// Shared config for the load-test scripts.
// Override via environment variables: BASE_URL, TEST_ID, SLO_P95_MS.

import http from 'k6/http';

export const BASE_URL = __ENV.BASE_URL || 'http://54.159.29.182';

// 70% feed / 30% search, matching the read-heavy profile of the app.
export const PATHS = [
  { path: '/api/feed?sort=latest&limit=20', kind: 'feed' },
  { path: '/api/feed?sort=latest&limit=20', kind: 'feed' },
  { path: '/api/feed?sort=popular&limit=20', kind: 'feed' },
  { path: '/api/feed?sort=latest&limit=10', kind: 'feed' },
  { path: '/api/feed?sort=popular&limit=10', kind: 'feed' },
  { path: '/api/feed?sort=latest&limit=20', kind: 'feed' },
  { path: '/api/feed?sort=popular&limit=20', kind: 'feed' },
  { path: '/api/search?q=hujan&limit=20', kind: 'search' },
  { path: '/api/search?q=senja&limit=20', kind: 'search' },
  { path: '/api/search?q=alam&limit=20', kind: 'search' },
];

export const TREND_STATS = ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'];

export function pickPath() {
  return PATHS[Math.floor(Math.random() * PATHS.length)];
}

// 429 is an expected response above the rate limit, not a server failure.
export function expectedStatuses() {
  return http.expectedStatuses(200, 429);
}
