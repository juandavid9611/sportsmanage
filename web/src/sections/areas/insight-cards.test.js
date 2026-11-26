import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import {
  errorKind,
  CARD_SPECS,
  cardsToView,
  scopeLayout,
  currentPeriod,
  categoryOptions,
  ERROR_LOCALE_KEYS,
} from './insight-cards.js';
/* eslint-enable import/extensions */

const t = (key) => key;

// Every card id of plan section 3 (W1 and the W2 ones), so W2 only needs data.
const ALL_CARD_IDS = [
  'attendance',
  'player',
  'player_callups',
  'team_record',
  'top_scorers',
  'top_assists',
  'discipline',
  'mvp',
  'attendance_summary',
  'lowest_attendance',
  'highest_attendance',
  'attendance_by_player',
  'minutes_spread',
  'competition_records',
  'training_load',
  'my_payments',
  'collection',
  'receivables',
  'top_debtors',
  'budget',
  'month_balance',
  'cash',
  'expenses_pending',
];

test('CARD_SPECS covers every card id of the plan, with title and label keys', () => {
  assert.deepEqual(Object.keys(CARD_SPECS).sort(), [...ALL_CARD_IDS].sort());
  Object.entries(CARD_SPECS).forEach(([id, spec]) => {
    assert.equal(spec.titleKey, `insight_card_${id}`);
    assert.ok(['stats', 'ranking'].includes(spec.kind), id);
    [...(spec.fields || []), ...(spec.rowFields || [])].forEach((field) => {
      assert.equal(field.labelKey, `insight_field_${field.key}`);
      assert.ok(['int', 'pct', 'money', 'ratio', 'date', 'flag'].includes(field.format), field.key);
    });
    if (spec.kind === 'ranking') assert.ok(spec.rowFields.length > 0, id);
    if (spec.kind === 'stats') assert.ok(spec.fields.length > 0, id);
  });
});

test('the financial card fields are the names of the response envelope (plan 3.5)', () => {
  const keys = (id) => CARD_SPECS[id].fields.map((field) => field.key);
  const rowKeys = (id) => CARD_SPECS[id].rowFields.map((field) => field.key);
  assert.deepEqual(keys('my_payments'), [
    'outstanding',
    'openCharges',
    'overdueCharges',
    'overdueAmount',
    'nextDueDate',
    'nextDueAmount',
  ]);
  assert.deepEqual(keys('collection'), [
    'billed',
    'collected',
    'pending',
    'charges',
    'paidFull',
    'collectionPct',
  ]);
  assert.deepEqual(keys('receivables'), [
    'outstanding',
    'overdueAmount',
    'overdueCharges',
    'openCharges',
    'debtors',
  ]);
  assert.deepEqual(rowKeys('top_debtors'), ['outstanding', 'hasOverdue']);
  assert.deepEqual(keys('budget'), [
    'budgeted',
    'spentInBudget',
    'outOfBudget',
    'outOfBudgetCount',
    'spentAll',
    'remaining',
    'progressPct',
    'over',
  ]);
  assert.deepEqual(keys('month_balance'), ['expected', 'actual']);
  assert.deepEqual(keys('cash'), ['total']);
  assert.deepEqual(rowKeys('cash'), ['balance']);
});

test('unknown card ids are dropped and the server order is kept', () => {
  const view = cardsToView(
    {
      scope: { kind: 'account' },
      cards: [
        { id: 'mvp', kind: 'ranking', rows: [] },
        { id: 'from_the_future', kind: 'stats', stats: { x: 1 } },
        { id: 'team_record', kind: 'stats', stats: { played: 3 } },
      ],
    },
    t
  );
  assert.deepEqual(
    view.map((card) => card.id),
    ['mvp', 'team_record']
  );
  assert.deepEqual(cardsToView(null, t), []);
  assert.deepEqual(cardsToView({ cards: null }, t), []);
});

test('a stats card maps every field with its label, in spec order', () => {
  const [card] = cardsToView(
    {
      cards: [
        {
          id: 'attendance',
          kind: 'stats',
          stats: { sessionsTotal: 10, sessionsAttended: 7, attendancePct: 70, late: 2 },
        },
      ],
    },
    t
  );
  assert.equal(card.title, 'insight_card_attendance');
  assert.equal(card.kind, 'stats');
  assert.deepEqual(
    card.stats.map((stat) => [stat.key, stat.label, stat.value]),
    [
      ['sessionsAttended', 'insight_field_sessionsAttended', '7'],
      ['sessionsTotal', 'insight_field_sessionsTotal', '10'],
      ['attendancePct', 'insight_field_attendancePct', '70%'],
      ['late', 'insight_field_late', '2'],
    ]
  );
});

test('a ranking card maps rows with name and columns', () => {
  const [card] = cardsToView(
    {
      cards: [
        {
          id: 'lowest_attendance',
          kind: 'ranking',
          rows: [{ userId: 'u1', name: 'Ana', attended: 1, total: 4, pct: 25 }, { userId: 'u2' }],
        },
      ],
    },
    t
  );
  assert.deepEqual(
    card.columns.map((column) => column.key),
    ['attended', 'total', 'pct']
  );
  assert.deepEqual(card.rows[0], {
    id: 'u1',
    name: 'Ana',
    values: [
      { key: 'attended', format: 'int', raw: 1, value: '1' },
      { key: 'total', format: 'int', raw: 4, value: '4' },
      { key: 'pct', format: 'pct', raw: 25, value: '25%' },
    ],
  });
  assert.equal(card.rows[1].name, '-');
  assert.deepEqual(
    card.rows[1].values.map((value) => value.value),
    ['0', '0', '-']
  );
});

test('money is formatted with the response currency', () => {
  const response = (currency) => ({
    currency,
    cards: [{ id: 'month_balance', kind: 'stats', stats: { expected: 1500000, actual: -2000 } }],
  });
  const [cop] = cardsToView(response('COP'), t);
  assert.match(cop.stats[0].value, /COP/);
  assert.match(cop.stats[0].value, /1,500,000/);
  const [usd] = cardsToView(response('USD'), t);
  assert.match(usd.stats[0].value, /\$/);
  assert.doesNotMatch(usd.stats[0].value, /COP/);

  // An injected formatter receives the currency (the page passes fCurrency).
  const seen = [];
  cardsToView(response('EUR'), t, {
    money: (value, currency) => {
      seen.push([value, currency]);
      return 'x';
    },
  });
  assert.deepEqual(seen, [
    [1500000, 'EUR'],
    [-2000, 'EUR'],
  ]);

  // No currency in the response: COP (the account default).
  const [fallback] = cardsToView({ cards: response(undefined).cards }, t);
  assert.match(fallback.stats[0].value, /COP/);
});

test('missing fields render "0" for counts and "-" for the rest; flags render their label or nothing', () => {
  const [card] = cardsToView({ cards: [{ id: 'my_payments', kind: 'stats', stats: {} }] }, t);
  assert.deepEqual(
    card.stats.map((stat) => stat.value),
    ['-', '0', '0', '-', '-', '-']
  );
  const [budget] = cardsToView(
    { cards: [{ id: 'budget', kind: 'stats', stats: { over: true, progressPct: 100 } }] },
    t
  );
  const over = budget.stats.find((stat) => stat.key === 'over');
  assert.equal(over.value, 'insight_field_over');
  const [notOver] = cardsToView({ cards: [{ id: 'budget', kind: 'stats', stats: { over: false } }] }, t);
  assert.equal(notOver.stats.find((stat) => stat.key === 'over').value, '');
});

test('dates and ratios', () => {
  const [payments, player] = cardsToView(
    {
      cards: [
        {
          id: 'my_payments',
          kind: 'stats',
          stats: { nextDueDate: '2026-12-05', nextDueAmount: 80000 },
        },
        { id: 'player', kind: 'stats', stats: { goalsPerMatch: 0.6667 } },
      ],
    },
    t,
    { date: (value) => `D:${value}` }
  );
  assert.equal(payments.stats.find((stat) => stat.key === 'nextDueDate').value, 'D:2026-12-05');
  assert.equal(player.stats.find((stat) => stat.key === 'goalsPerMatch').value, '0.67');
  // Default date format: the ISO day as sent.
  const [plain] = cardsToView(
    { cards: [{ id: 'my_payments', stats: { nextDueDate: '2026-12-05T00:00:00Z' } }] },
    t
  );
  assert.equal(plain.stats.find((stat) => stat.key === 'nextDueDate').value, '2026-12-05');
});

test('a card with stats and rows (cash) maps both; fields at the top level are read too', () => {
  const [cash] = cardsToView(
    {
      currency: 'COP',
      cards: [
        {
          id: 'cash',
          kind: 'stats',
          stats: { total: 300 },
          rows: [{ id: 'b1', name: 'Caja', balance: 300 }],
        },
      ],
    },
    t,
    { money: (value) => `$${value}` }
  );
  assert.equal(cash.kind, 'ranking');
  assert.deepEqual(
    cash.stats.map((stat) => stat.value),
    ['$300']
  );
  assert.deepEqual(cash.rows, [
    { id: 'b1', name: 'Caja', values: [{ key: 'balance', format: 'money', raw: 300, value: '$300' }] },
  ]);

  const [flat] = cardsToView(
    { cards: [{ id: 'month_balance', expected: 5, actual: 1 }] },
    t,
    { money: (value) => `$${value}` }
  );
  assert.deepEqual(
    flat.stats.map((stat) => stat.value),
    ['$5', '$1']
  );
});

test('scopeLayout: a self response never maps to the team layout', () => {
  assert.equal(scopeLayout({ kind: 'self', workspaceIds: ['w1'] }), 'self');
  assert.equal(scopeLayout({ kind: 'workspace' }), 'team');
  assert.equal(scopeLayout({ kind: 'account' }), 'team');
  assert.equal(scopeLayout(null), 'self');
  assert.equal(scopeLayout({ kind: 'surprise' }), 'self');
});

test('errorKind maps the HTTP status to the designed state', () => {
  assert.equal(errorKind(403), 'forbidden');
  assert.equal(errorKind(404), 'unavailable');
  assert.equal(errorKind(503), 'unavailable');
  assert.equal(errorKind(500), 'generic');
  assert.equal(errorKind(undefined), 'generic');
  assert.deepEqual(ERROR_LOCALE_KEYS, {
    forbidden: 'insight_error_forbidden',
    unavailable: 'insight_error_unavailable',
    generic: 'insight_error_generic',
  });
});

test('categoryOptions: every workspace for an admin, the coached ones for a coach, none for self', () => {
  const allWorkspaces = [
    { id: 'w2', name: 'Sub 17' },
    { id: 'w1', name: 'Primera' },
  ];
  const workspaces = [
    { id: 'w1', name: 'Primera', role: 'coach' },
    { id: 'w3', name: 'Veteranos', role: 'user' },
  ];
  assert.deepEqual(
    categoryOptions({ kind: 'account' }, { workspaces, allWorkspaces }).map((w) => w.id),
    ['w1', 'w2']
  );
  assert.deepEqual(
    categoryOptions({ kind: 'workspace' }, { workspaces, allWorkspaces }).map((w) => w.id),
    ['w1']
  );
  assert.deepEqual(categoryOptions({ kind: 'self' }, { workspaces, allWorkspaces }), []);
  assert.deepEqual(categoryOptions(null, {}), []);
});

test('currentPeriod is the month in Bogota (UTC-5)', () => {
  assert.equal(currentPeriod(new Date('2026-12-01T03:00:00Z')), '2026-11');
  assert.equal(currentPeriod(new Date('2026-12-01T06:00:00Z')), '2026-12');
  assert.equal(currentPeriod(new Date('2027-01-15T12:00:00Z')), '2027-01');
});
