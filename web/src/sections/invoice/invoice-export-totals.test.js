/* eslint-disable import/extensions */
import test from 'node:test';
import assert from 'node:assert/strict';

import { sumRows, statusLabelKey, buildStatusSummary } from './invoice-export-totals.js';

const row = (statusKey, amount, paid, remaining) => ({
  statusKey,
  status: statusKey,
  amount,
  paid,
  remaining,
});

const rows = [
  row('paid', 100, 100, 0),
  row('partial', 200, 50, 150),
  row('overdue', 300, 0, 300),
  row('canceled', 1000, 0, 1000),
];

test('a canceled charge is counted as a row but adds no money to any total', () => {
  assert.deepEqual(sumRows(rows), { amount: 600, paid: 150, remaining: 450 });
  const summary = buildStatusSummary(rows);
  const canceled = summary.find((s) => s.statusKey === 'canceled');
  assert.deepEqual(
    { count: canceled.count, amount: canceled.amount, remaining: canceled.remaining },
    { count: 1, amount: 0, remaining: 0 }
  );
  assert.equal(
    summary.reduce((sum, s) => sum + s.remaining, 0),
    sumRows(rows).remaining
  );
});

test('the summary follows the tab order and puts other statuses last', () => {
  const keys = buildStatusSummary(rows).map((s) => s.statusKey);
  assert.deepEqual(keys, ['partial', 'overdue', 'paid', 'canceled']);
});

test('the API spelling canceled maps to the locale key cancelled', () => {
  assert.equal(statusLabelKey('canceled'), 'cancelled');
  assert.equal(statusLabelKey('paid'), 'paid');
});
