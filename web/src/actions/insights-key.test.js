import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import { insightsKey } from './insights-key.js';
/* eslint-enable import/extensions */

test('the key is the request URL with sorted params, empty ones left out', () => {
  assert.equal(insightsKey('training', { days: 90 }), '/insights/training?days=90');
  assert.equal(
    insightsKey('competitive', { workspace_id: 'w1', days: 30 }),
    '/insights/competitive?days=30&workspace_id=w1'
  );
  assert.equal(
    insightsKey('financial', { period: '2026-11', workspace_id: '', days: undefined }),
    '/insights/financial?period=2026-11'
  );
  assert.equal(insightsKey('financial', {}), '/insights/financial');
  assert.equal(insightsKey('financial'), '/insights/financial');
});

test('the same filters give the same key whatever their order (SWR dedupes the panel and the hub)', () => {
  assert.equal(
    insightsKey('competitive', { days: 90, workspace_id: null }),
    insightsKey('competitive', { workspace_id: undefined, days: 90 })
  );
});

test('values are URL-encoded', () => {
  assert.equal(insightsKey('training', { workspace_id: 'a b&c' }), '/insights/training?workspace_id=a%20b%26c');
});
