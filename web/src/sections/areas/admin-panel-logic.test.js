import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import { countActiveUsers, countOrdersByStatus, countActiveProducts } from './admin-panel-logic.js';
/* eslint-enable import/extensions */

test('orders are counted by pending, processing and paid; other statuses only in the total', () => {
  const orders = [
    { status: 'pending' },
    { status: 'pending' },
    { status: 'processing' },
    { status: 'paid' },
    { status: 'completed' },
    { status: 'cancelled' },
    { status: 'refunded' },
    {},
  ];
  assert.deepEqual(countOrdersByStatus(orders), { pending: 2, processing: 1, paid: 1, total: 8 });
});

test('no orders, or not a list: all zero', () => {
  const zero = { pending: 0, processing: 0, paid: 0, total: 0 };
  assert.deepEqual(countOrdersByStatus([]), zero);
  assert.deepEqual(countOrdersByStatus(undefined), zero);
  assert.deepEqual(countOrdersByStatus({ items: [] }), zero);
});

test('active products are the published ones (a product without `publish` counts, as in the form)', () => {
  const products = [{ publish: 'published' }, { publish: 'draft' }, {}, { publish: 'published' }];
  assert.deepEqual(countActiveProducts(products), { active: 3, total: 4 });
  assert.deepEqual(countActiveProducts(null), { active: 0, total: 0 });
});

test('active users leave the disabled ones out', () => {
  const users = [
    { status: 'active', confirmationStatus: 'confirmed' },
    { status: 'active', confirmationStatus: 'pending' },
    { status: 'disabled' },
    {},
  ];
  assert.deepEqual(countActiveUsers(users), { active: 3, total: 4 });
  assert.deepEqual(countActiveUsers(undefined), { active: 0, total: 0 });
});
