import http from 'k6/http';
import { check } from 'k6';
import { BASE_URL } from './lib.js';

export const options = {
  vus: 1,
  iterations: 1,
  thresholds: {
    http_req_failed: ['rate==0'],
    checks: ['rate==1'],
  },
  summaryTrendStats: ['avg', 'min', 'med', 'p(95)', 'max'],
};

export default function () {
  const health = http.get(`${BASE_URL}/health`);
  check(health, { 'health 200': (r) => r.status === 200 });

  const home = http.get(`${BASE_URL}/`);
  check(home, { 'frontend 200': (r) => r.status === 200 });

  const feed = http.get(`${BASE_URL}/api/feed?sort=latest&limit=1`);
  check(feed, {
    'feed 200': (r) => r.status === 200,
    'feed has items': (r) => {
      try {
        return Array.isArray(JSON.parse(r.body).items) && JSON.parse(r.body).items.length > 0;
      } catch (e) {
        return false;
      }
    },
  });

  let item;
  try {
    item = JSON.parse(feed.body).items[0];
  } catch (e) {
    item = null;
  }

  check(item !== null, { 'poem id available': (v) => v === true });
  if (!item) {
    return;
  }

  const detail = http.get(`${BASE_URL}/api/feed/poems/${item.poem_id}`);
  check(detail, { 'poem detail 200': (r) => r.status === 200 });

  const authorPoems = http.get(`${BASE_URL}/api/feed/users/${item.author_id}/poems?limit=5`);
  check(authorPoems, { 'author poems 200': (r) => r.status === 200 });

  const profile = http.get(`${BASE_URL}/api/profiles/${item.author_id}`);
  check(profile, { 'profile 200': (r) => r.status === 200 });

  const search = http.get(`${BASE_URL}/api/search?q=hujan&limit=5`);
  check(search, {
    'search 200': (r) => r.status === 200,
    'search has items': (r) => {
      try {
        return Array.isArray(JSON.parse(r.body).items);
      } catch (e) {
        return false;
      }
    },
  });

  const popular = http.get(`${BASE_URL}/api/feed?sort=popular&limit=5`);
  check(popular, { 'popular feed 200': (r) => r.status === 200 });
}
