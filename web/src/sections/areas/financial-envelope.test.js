import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import { cardsToView, scopeLayout, financeScope } from './insight-cards.js';
/* eslint-enable import/extensions */

// Fixtures with the exact envelope of A1's `GET /insights/financial`.

const t = (key) => key;
const money = (value, currency) => `${currency} ${value}`;

const envelope = (scope, cards) => ({
  pillar: 'financial',
  scope,
  period: '2026-11',
  currency: 'COP',
  generatedAt: '2026-11-25T15:00:00+00:00',
  cards,
});

const SELF = envelope({ kind: 'self', workspaceIds: ['w1'], clubWideOmitted: false }, [
  {
    id: 'my_payments',
    kind: 'stats',
    stats: {
      outstanding: 120000,
      openCharges: 2,
      overdueCharges: 1,
      overdueAmount: 60000,
      nextDueDate: null,
      nextDueAmount: null,
    },
  },
]);

const COLLECTION = {
  id: 'collection',
  kind: 'stats',
  stats: { billed: 1000, collected: 600, pending: 400, charges: 10, paidFull: 5, collectionPct: 60 },
};
const RECEIVABLES = {
  id: 'receivables',
  kind: 'stats',
  stats: { outstanding: 900, overdueAmount: 300, overdueCharges: 3, openCharges: 7, debtors: 4 },
};
const TOP_DEBTORS = {
  id: 'top_debtors',
  kind: 'ranking',
  rows: [
    { userId: 'u1', name: 'Ana', outstanding: 500, hasOverdue: true },
    { userId: 'u2', name: '', outstanding: 400, hasOverdue: false },
  ],
};
const BUDGET = {
  id: 'budget',
  kind: 'stats',
  stats: {
    budgeted: 800,
    spentInBudget: 700,
    outOfBudget: 200,
    outOfBudgetCount: 1,
    spentAll: 900,
    remaining: 100,
    progressPct: 88,
    over: false,
  },
};
const MONTH_BALANCE = { id: 'month_balance', kind: 'stats', stats: { expected: 200, actual: -300 } };
const CASH = {
  id: 'cash',
  kind: 'list',
  stats: { total: 1500 },
  rows: [
    { id: 'b1', name: 'Bancolombia', balance: 1000 },
    { id: 'b2', name: 'Caja menor', balance: 500 },
  ],
};
const EXPENSES_PENDING = {
  id: 'expenses_pending',
  kind: 'stats',
  stats: {
    pendingApprovalCount: 2,
    pendingApprovalAmount: 250,
    approvedUnpaidCount: 1,
    approvedUnpaidAmount: 75,
  },
};

const ACCOUNT = envelope({ kind: 'account', workspaceIds: null, clubWideOmitted: false }, [
  COLLECTION,
  RECEIVABLES,
  TOP_DEBTORS,
  BUDGET,
  MONTH_BALANCE,
  CASH,
  EXPENSES_PENDING,
]);

const NARROWED = envelope({ kind: 'account', workspaceIds: ['w2'], clubWideOmitted: true }, [
  COLLECTION,
  RECEIVABLES,
  TOP_DEBTORS,
  EXPENSES_PENDING,
]);

const values = (card) => Object.fromEntries(card.stats.map((stat) => [stat.key, stat.value]));

test('self: one my_payments card, nulls render "-", no category filter, personal layout', () => {
  const cards = cardsToView(SELF, t, { money });
  assert.deepEqual(
    cards.map((card) => card.id),
    ['my_payments']
  );
  assert.deepEqual(values(cards[0]), {
    outstanding: 'COP 120000',
    openCharges: '2',
    overdueCharges: '1',
    overdueAmount: 'COP 60000',
    nextDueDate: '-',
    nextDueAmount: '-',
  });
  assert.deepEqual(financeScope(SELF), { kind: 'self', showCategory: false, clubWideOmitted: false });
  assert.equal(scopeLayout(SELF.scope), 'self');
});

test('self with a next due date', () => {
  const response = envelope(SELF.scope, [
    { ...SELF.cards[0], stats: { ...SELF.cards[0].stats, nextDueDate: '2026-12-05', nextDueAmount: 80000 } },
  ]);
  const [card] = cardsToView(response, t, { money });
  assert.equal(values(card).nextDueDate, '2026-12-05');
  assert.equal(values(card).nextDueAmount, 'COP 80000');
});

test('account: the seven cards in server order, every field mapped', () => {
  const cards = cardsToView(ACCOUNT, t, { money });
  assert.deepEqual(
    cards.map((card) => card.id),
    ['collection', 'receivables', 'top_debtors', 'budget', 'month_balance', 'cash', 'expenses_pending']
  );
  const byId = Object.fromEntries(cards.map((card) => [card.id, card]));

  assert.deepEqual(values(byId.collection), {
    billed: 'COP 1000',
    collected: 'COP 600',
    pending: 'COP 400',
    charges: '10',
    paidFull: '5',
    collectionPct: '60%',
  });
  assert.deepEqual(values(byId.receivables), {
    outstanding: 'COP 900',
    overdueAmount: 'COP 300',
    overdueCharges: '3',
    openCharges: '7',
    debtors: '4',
  });
  assert.deepEqual(values(byId.budget), {
    budgeted: 'COP 800',
    spentInBudget: 'COP 700',
    outOfBudget: 'COP 200',
    outOfBudgetCount: '1',
    spentAll: 'COP 900',
    remaining: 'COP 100',
    progressPct: '88%',
    over: '',
  });
  assert.deepEqual(values(byId.month_balance), { expected: 'COP 200', actual: 'COP -300' });
  assert.deepEqual(values(byId.expenses_pending), {
    pendingApprovalCount: '2',
    pendingApprovalAmount: 'COP 250',
    approvedUnpaidCount: '1',
    approvedUnpaidAmount: 'COP 75',
  });

  // Ranking with the hasOverdue flag (label when true, nothing when false); a blank name renders "-".
  assert.deepEqual(
    byId.top_debtors.rows.map((row) => [row.id, row.name, ...row.values.map((value) => value.value)]),
    [
      ['u1', 'Ana', 'COP 500', 'insight_field_hasOverdue'],
      ['u2', '-', 'COP 400', ''],
    ]
  );

  // cash (kind 'list'): the total plus one row per bank account.
  assert.equal(byId.cash.kind, 'ranking');
  assert.deepEqual(values(byId.cash), { total: 'COP 1500' });
  assert.deepEqual(
    byId.cash.rows.map((row) => [row.id, row.name, row.values[0].value]),
    [
      ['b1', 'Bancolombia', 'COP 1000'],
      ['b2', 'Caja menor', 'COP 500'],
    ]
  );

  assert.deepEqual(financeScope(ACCOUNT), {
    kind: 'account',
    showCategory: true,
    clubWideOmitted: false,
  });
  assert.equal(scopeLayout(ACCOUNT.scope), 'team');
});

test('budget over: the flag shows its label', () => {
  const response = envelope(ACCOUNT.scope, [{ ...BUDGET, stats: { ...BUDGET.stats, over: true } }]);
  const [card] = cardsToView(response, t, { money });
  assert.equal(values(card).over, 'insight_field_over');
});

test('narrowed account: four cards and clubWideOmitted read from inside scope', () => {
  const cards = cardsToView(NARROWED, t, { money });
  assert.deepEqual(
    cards.map((card) => card.id),
    ['collection', 'receivables', 'top_debtors', 'expenses_pending']
  );
  assert.deepEqual(financeScope(NARROWED), {
    kind: 'account',
    showCategory: true,
    clubWideOmitted: true,
  });
  // A top-level clubWideOmitted (not the real envelope) is ignored.
  assert.equal(financeScope({ scope: { kind: 'account' }, clubWideOmitted: true }).clubWideOmitted, false);
});

test('no response or an unknown scope is treated as self', () => {
  assert.deepEqual(financeScope(null), { kind: 'self', showCategory: false, clubWideOmitted: false });
  assert.deepEqual(financeScope({ scope: { kind: 'club', clubWideOmitted: true } }), {
    kind: 'self',
    showCategory: false,
    clubWideOmitted: false,
  });
});
