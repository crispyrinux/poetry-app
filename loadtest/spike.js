import http from 'k6/http';
import { check } from 'k6';
import { Rate, Trend } from 'k6/metrics';
import { BASE_URL, TREND_STATS, pickPath } from './lib.js';

const P95_MS = Number(__ENV.SLO_P95_MS || 2500);

const rateLimited = new Rate('rate_limited_429_rate');
const serverErrors = new Rate('server_errors_5xx_rate');
const unexpectedErrors = new Rate('unexpected_errors_rate');
const duration = new Trend('spike_duration', true);

export const options = {
  scenarios: {
    spike: {
      executor: 'ramping-arrival-rate',
      startRate: 1,
      timeUnit: '1s',
      preAllocatedVUs: 30,
      maxVUs: 150,
      stages: [
        { target: 30, duration: '5s' },
        { target: 30, duration: '15s' },
        { target: 0, duration: '5s' },
      ],
      tags: { scenario: 'spike' },
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    'http_req_duration{expected_response:true}': [`p(95)<${P95_MS}`],
    checks: ['rate>0.99'],
  },
  summaryTrendStats: TREND_STATS,
};

export default function () {
  const { path, kind } = pickPath();
  const res = http.get(BASE_URL + path, {
    tags: { endpoint: kind },
    responseCallback: http.expectedStatuses(200, 429),
  });

  rateLimited.add(res.status === 429);
  serverErrors.add(res.status >= 500);
  unexpectedErrors.add(res.status < 200 || (res.status >= 300 && res.status !== 429));

  duration.add(res.timings.duration);

  check(res, {
    'status 200 or 429': (r) => r.status === 200 || r.status === 429,
  });
}
