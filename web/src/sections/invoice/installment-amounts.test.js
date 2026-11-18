import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import {
  isLastInstallment,
  sumPendingAmounts,
  getReviewAmountError,
  getInstallmentSummary,
  sortSubmissionsByDate,
  getInitialReviewAmount,
} from './installment-amounts.js';
/* eslint-enable import/extensions */

const withInstallments = { installmentsEnabled: true, isLast: false, remainingBalance: 200000 };

test('sumPendingAmounts treats submissions without amount (null) as 0', () => {
  assert.equal(sumPendingAmounts([{ amount: null }, { amount: undefined }, {}]), 0);
  assert.equal(
    sumPendingAmounts([{ amount: 50000 }, { amount: null }, { amount: 1000.5 }]),
    51000.5
  );
  assert.equal(sumPendingAmounts(undefined), 0);
});

test('isLastInstallment counts approved and pending abonos, never rejected ones', () => {
  const base = { installmentsEnabled: true, maxInstallments: 3 };
  const subs = (...statuses) => statuses.map((status) => ({ status }));

  assert.equal(isLastInstallment({ ...base, submissions: subs('pending_review') }), false);
  assert.equal(
    isLastInstallment({ ...base, submissions: subs('approved', 'pending_review') }),
    false
  );
  assert.equal(
    isLastInstallment({ ...base, submissions: subs('approved', 'approved', 'pending_review') }),
    true
  );
  assert.equal(
    isLastInstallment({ ...base, submissions: subs('rejected', 'approved', 'pending_review') }),
    false
  );
  assert.equal(
    isLastInstallment({
      installmentsEnabled: false,
      maxInstallments: 3,
      submissions: subs('a', 'b', 'c'),
    }),
    false
  );
  assert.equal(
    isLastInstallment({ ...base, maxInstallments: null, submissions: subs('approved') }),
    false
  );
});

test('initial review amount: old submission amount, forced full balance, or empty', () => {
  assert.equal(getInitialReviewAmount({ amount: 50000 }, withInstallments), '50000');
  assert.equal(getInitialReviewAmount({ amount: null }, withInstallments), ''); // the real case: admin types it
  assert.equal(getInitialReviewAmount({}, withInstallments), '');
  // no installments or last installment: the amount is the whole balance
  assert.equal(
    getInitialReviewAmount({ amount: null }, { ...withInstallments, installmentsEnabled: false }),
    '200000'
  );
  assert.equal(
    getInitialReviewAmount({ amount: null }, { ...withInstallments, isLast: true }),
    '200000'
  );
  // an old amount wins over the forced one (the admin sees what the player typed)
  assert.equal(
    getInitialReviewAmount({ amount: 1000 }, { ...withInstallments, isLast: true }),
    '1000'
  );
});

test('review amount validation', () => {
  const err = (value, ctx = withInstallments) => getReviewAmountError(value, ctx);

  assert.equal(err('50000'), '');
  assert.equal(err(50000), '');
  assert.equal(err('1000.5'), '');
  assert.equal(err('200000'), ''); // exactly the balance
  assert.equal(err(''), 'label_installment_min');
  assert.equal(err(undefined), 'label_installment_min');
  assert.equal(err('0'), 'label_installment_min');
  assert.equal(err('-5'), 'label_installment_min');
  assert.equal(err('abc'), 'label_installment_min');
  assert.equal(err('1.234'), 'label_installment_min');
  assert.equal(err('200000.01'), 'label_installment_max');
  assert.equal(err('300000'), 'label_installment_max');
});

test('the last installment and requests without installments must cover the whole balance', () => {
  const last = { ...withInstallments, isLast: true };
  assert.equal(getReviewAmountError('50000', last), 'label_installment_last');
  assert.equal(getReviewAmountError('200000', last), '');
  const plain = { ...withInstallments, installmentsEnabled: false };
  assert.equal(getReviewAmountError('50000', plain), 'label_installment_last');
  assert.equal(getReviewAmountError('200000', plain), '');
});

test('getInstallmentSummary counts approved and pending, rejected frees the quota', () => {
  const subs = (...statuses) => statuses.map((status) => ({ status }));
  const base = { maxInstallments: 3, remainingBalance: 100 };

  assert.deepEqual(getInstallmentSummary({ ...base, submissions: [] }), {
    max: 3,
    used: 0,
    left: 3,
    state: 'open',
  });
  assert.deepEqual(
    getInstallmentSummary({ ...base, submissions: subs('approved', 'rejected') }),
    { max: 3, used: 1, left: 2, state: 'open' }
  );
  assert.equal(
    getInstallmentSummary({ ...base, submissions: subs('approved', 'pending_review') }).state,
    'last'
  );
  const exhausted = getInstallmentSummary({
    ...base,
    submissions: subs('approved', 'approved', 'pending_review'),
  });
  assert.equal(exhausted.state, 'exhausted');
  assert.equal(exhausted.left, 0);
});

test('getInstallmentSummary reports paid when there is no balance left', () => {
  const summary = getInstallmentSummary({
    maxInstallments: 3,
    remainingBalance: 0,
    submissions: [{ status: 'approved' }],
  });
  assert.equal(summary.state, 'paid');
  assert.equal(getInstallmentSummary({ remainingBalance: 5 }).state, 'exhausted');
});

test('sortSubmissionsByDate puts the newest first and tolerates missing dates', () => {
  const sorted = sortSubmissionsByDate([
    { id: 'a', submittedAt: '2026-01-01T10:00:00' },
    { id: 'c' },
    { id: 'b', submittedAt: '2026-02-01T10:00:00' },
  ]);
  assert.deepEqual(sorted.map((s) => s.id), ['b', 'a', 'c']);
  assert.deepEqual(sortSubmissionsByDate(undefined), []);
});
