import test from 'node:test';
import assert from 'node:assert/strict';

/* eslint-disable import/extensions */
import {
  NO_CATEGORY,
  countsAsIncome,
  summarizeIncome,
  computeMonthBalance,
  paymentRequestMonth,
} from './income-budget.js';
/* eslint-enable import/extensions */

test('the month of a payment request is its due date; the creation date only when there is none', () => {
  assert.equal(paymentRequestMonth({ dueDate: '2026-12-05T00:00:00', createDate: '2026-11-20' }), '2026-12');
  assert.equal(paymentRequestMonth({ dueDate: '2026-12-05', createDate: '2026-11-20' }), '2026-12');
  assert.equal(paymentRequestMonth({ dueDate: '', createDate: '2026-11-20' }), '2026-11');
  assert.equal(paymentRequestMonth({ dueDate: null, createDate: '2026-11-20T10:00:00' }), '2026-11');
  assert.equal(paymentRequestMonth({ dueDate: 'mañana', createDate: '2026-11-20' }), '2026-11');
  assert.equal(paymentRequestMonth({}), null);
  assert.equal(paymentRequestMonth(undefined), null);
});

test('canceled (and rejected) requests are not income; every real status counts', () => {
  ['paid', 'partial', 'pending', 'overdue', 'approval_pending'].forEach((status) =>
    assert.equal(countsAsIncome({ status }), true, status)
  );
  assert.equal(countsAsIncome({ status: 'canceled' }), false);
  assert.equal(countsAsIncome({ status: 'rejected' }), false);
});

const request = (over) => ({ dueDate: '2026-11-30', status: 'pending', totalAmount: 100000, category: 'Entrenos', ...over });

test('budgeted = total of the requests of the month, collected = what was really paid', () => {
  const result = summarizeIncome(
    [
      request({ status: 'paid' }), // legacy paid row: no paidAmount, counts as fully paid
      request({ status: 'partial', paidAmount: 40000 }),
      request({ status: 'pending', paidAmount: 0 }),
      request({ status: 'overdue' }),
      request({ status: 'approval_pending', paidAmount: 0 }), // a waiting receipt is not money yet
      request({ status: 'canceled', totalAmount: 999999 }),
      request({ dueDate: '2026-10-30', status: 'paid' }), // another month
      request({ dueDate: '2026-12-01' }), // another month
    ],
    '2026-11'
  );
  assert.equal(result.count, 5);
  assert.equal(result.paidCount, 1);
  assert.equal(result.budgeted, 500000);
  assert.equal(result.collected, 140000);
  assert.equal(result.pending, 360000);
  assert.ok(Math.abs(result.progress - 28) < 1e-9);
});

test('a request with no due date falls in the month it was created', () => {
  const result = summarizeIncome(
    [request({ dueDate: undefined, createDate: '2026-11-03' }), request({ dueDate: '', createDate: '2026-10-03' })],
    '2026-11'
  );
  assert.equal(result.count, 1);
  assert.equal(result.budgeted, 100000);
});

test('a request paid in full by installments counts as paid; one over-collected is not negative pending', () => {
  const result = summarizeIncome(
    [request({ status: 'paid', paidAmount: 100000 }), request({ status: 'partial', paidAmount: 100000 })],
    '2026-11'
  );
  assert.equal(result.paidCount, 2);
  assert.equal(result.pending, 0);
  assert.equal(result.progress, 100);
  // a zero-value request is never "paid" just because 0 >= 0
  assert.equal(summarizeIncome([request({ totalAmount: 0 })], '2026-11').paidCount, 0);
});

test('groups by concept, biggest budget first, each with its own paid-of-total count', () => {
  const result = summarizeIncome(
    [
      request({ category: 'Mensualidad', status: 'paid', totalAmount: 50000 }),
      request({ category: 'Mensualidad', status: 'pending', totalAmount: 50000 }),
      request({ category: 'Mensualidad', status: 'partial', totalAmount: 50000, paidAmount: 20000 }),
      request({ category: 'Entrenos', status: 'paid', totalAmount: 10000 }),
      request({ category: '', status: 'pending', totalAmount: 5000 }),
      request({ category: undefined, status: 'pending', totalAmount: 1000 }),
    ],
    '2026-11'
  );
  assert.deepEqual(
    result.groups.map((g) => [g.category, g.count, g.paidCount, g.budgeted, g.collected, g.pending]),
    [
      ['Mensualidad', 3, 1, 150000, 70000, 80000],
      ['Entrenos', 1, 1, 10000, 10000, 0],
      [NO_CATEGORY, 2, 0, 6000, 0, 6000],
    ]
  );
  assert.ok(Math.abs(result.groups[0].progress - (70000 / 150000) * 100) < 1e-9);
  // the groups add up to the totals
  assert.equal(result.groups.reduce((s, g) => s + g.budgeted, 0), result.budgeted);
  assert.equal(result.groups.reduce((s, g) => s + g.collected, 0), result.collected);
  assert.equal(result.groups.reduce((s, g) => s + g.count, 0), result.count);
});

test('nothing in the month gives zeros and no groups', () => {
  [[], undefined, [request({ dueDate: '2026-01-01' })]].forEach((input) =>
    assert.deepEqual(summarizeIncome(input, '2026-11'), {
      count: 0,
      paidCount: 0,
      budgeted: 0,
      collected: 0,
      pending: 0,
      progress: 0,
      groups: [],
    })
  );
});

test('month balance: expected = budgeted income - budgeted expenses; actual = collected - everything spent', () => {
  const income = { budgeted: 1000000, collected: 600000 };
  const expenses = { budgeted: 700000, spent: 300000, spentAll: 350000 };
  assert.deepEqual(computeMonthBalance(income, expenses), {
    expected: 300000,
    actual: 250000,
    expectedNegative: false,
    actualNegative: false,
  });
  const deficit = computeMonthBalance({ budgeted: 100, collected: 0 }, { budgeted: 500, spentAll: 80 });
  assert.equal(deficit.expected, -400);
  assert.equal(deficit.actual, -80);
  assert.equal(deficit.expectedNegative && deficit.actualNegative, true);
  assert.deepEqual(computeMonthBalance(undefined, undefined), {
    expected: 0,
    actual: 0,
    expectedNegative: false,
    actualNegative: false,
  });
});
