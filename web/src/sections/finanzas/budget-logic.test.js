import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import {
  toggleItem,
  toMonthKey,
  copySelection,
  previousMonth,
  isSameSelection,
  setItemQuantity,
  progressPercent,
  selectionToPayload,
  filterMonthExpenses,
  computeBudgetStatus,
  summarizeCollections,
  quantitiesToSelection,
} from './budget-logic.js';
/* eslint-enable import/extensions */

const items = [
  { id: 'i_cancha', category: 'Cancha', name: 'Cancha', unit_cost: 800000, is_active: true },
  { id: 'i_dt', category: 'Entrenador', name: 'Entrenador', unit_cost: 1500000, is_active: true },
  { id: 'i_arb', category: 'Arbitraje', name: 'Arbitraje', unit_cost: 100000, is_active: true },
  { id: 'i_old', category: 'Otros', name: 'Viejo', unit_cost: 50000, is_active: false },
];

test('toMonthKey reads YYYY-MM from a date or ISO string and rejects junk', () => {
  assert.equal(toMonthKey('2026-11-18'), '2026-11');
  assert.equal(toMonthKey('2026-03-01T10:00:00Z'), '2026-03');
  assert.equal(toMonthKey('2026-13-01'), null);
  assert.equal(toMonthKey(undefined), null);
  assert.equal(toMonthKey(20261118), null);
});

test('previousMonth wraps around the year', () => {
  assert.equal(previousMonth('2026-11'), '2026-10');
  assert.equal(previousMonth('2026-01'), '2025-12');
  assert.equal(previousMonth('2026-03'), '2026-02');
});

test('quantitiesToSelection keeps only positive quantities', () => {
  assert.deepEqual(
    quantitiesToSelection([
      { item_id: 'a', quantity: 2 },
      { item_id: 'b', quantity: 0 },
    ]),
    { a: 2 }
  );
  assert.deepEqual(quantitiesToSelection(undefined), {});
});

test('toggleItem includes with quantity 1 and removes without touching the original', () => {
  const base = { i_cancha: 3 };
  const added = toggleItem(base, 'i_dt', true);
  assert.deepEqual(added, { i_cancha: 3, i_dt: 1 });
  assert.deepEqual(base, { i_cancha: 3 });
  assert.deepEqual(toggleItem(added, 'i_cancha', false), { i_dt: 1 });
  // marking an already included item keeps its quantity
  assert.deepEqual(toggleItem(base, 'i_cancha', true), { i_cancha: 3 });
});

test('setItemQuantity accepts integers >= 1 and ignores invalid input', () => {
  const base = { i_arb: 1 };
  assert.deepEqual(setItemQuantity(base, 'i_arb', 4), { i_arb: 4 });
  assert.deepEqual(setItemQuantity(base, 'i_arb', '6'), { i_arb: 6 });
  assert.deepEqual(setItemQuantity(base, 'i_arb', 2.9), { i_arb: 2 });
  assert.equal(setItemQuantity(base, 'i_arb', 0), base);
  assert.equal(setItemQuantity(base, 'i_arb', -3), base);
  assert.equal(setItemQuantity(base, 'i_arb', ''), base);
  assert.equal(setItemQuantity(base, 'i_arb', 'abc'), base);
});

test('isSameSelection ignores zero quantities and key order', () => {
  assert.equal(isSameSelection({ a: 1, b: 2 }, { b: 2, a: 1 }), true);
  assert.equal(isSameSelection({ a: 1, b: 0 }, { a: 1 }), true);
  assert.equal(isSameSelection({ a: 1 }, { a: 2 }), false);
  assert.equal(isSameSelection({}, undefined), true);
});

test('copySelection copies the previous month but drops items that are inactive now or unknown', () => {
  const previous = [
    { item_id: 'i_cancha', quantity: 1 },
    { item_id: 'i_arb', quantity: 4 },
    { item_id: 'i_old', quantity: 2 },
    { item_id: 'i_deleted', quantity: 1 },
  ];
  assert.deepEqual(copySelection(previous, items), { i_cancha: 1, i_arb: 4 });
  assert.deepEqual(copySelection([], items), {});
});

test('selectionToPayload sends every active item (0 = remove) and never touches inactive ones', () => {
  assert.deepEqual(selectionToPayload({ i_cancha: 1, i_arb: 4, i_old: 9 }, items), [
    { item_id: 'i_cancha', quantity: 1 },
    { item_id: 'i_dt', quantity: 0 },
    { item_id: 'i_arb', quantity: 4 },
  ]);
});

test('filterMonthExpenses uses expense_date and skips rejected expenses', () => {
  const expenses = [
    { id: 1, expense_date: '2026-11-02', status: 'pendiente', total_amount: 10 },
    { id: 2, expense_date: '2026-11-30', status: 'pagado', total_amount: 10 },
    { id: 3, expense_date: '2026-10-31', status: 'pagado', total_amount: 10 },
    { id: 4, expense_date: '2026-11-15', status: 'rechazado', total_amount: 10 },
    { id: 5, status: 'pagado', total_amount: 10 },
  ];
  assert.deepEqual(
    filterMonthExpenses(expenses, '2026-11').map((e) => e.id),
    [1, 2]
  );
});

test('progressPercent caps at 100 and handles a zero budget', () => {
  assert.equal(progressPercent(50, 200), 25);
  assert.equal(progressPercent(500, 200), 100);
  assert.equal(progressPercent(0, 0), 0);
  assert.equal(progressPercent(10, 0), 100);
});

test('computeBudgetStatus: budgeted = unit_cost x quantity vs spent on the linked item, plus out-of-budget', () => {
  const expenses = [
    { expense_date: '2026-11-05', status: 'pagado', total_amount: 800000, budget_item_id: 'i_cancha', budget_quantity: 1 },
    { expense_date: '2026-11-10', status: 'aprobado', total_amount: 450000, budget_item_id: 'i_arb', budget_quantity: 3 },
    { expense_date: '2026-11-12', status: 'pendiente', total_amount: 60000 }, // sin ítem
    { expense_date: '2026-11-13', status: 'pagado', total_amount: 25000, budget_item_id: 'i_dt' }, // ítem no incluido
    { expense_date: '2026-11-14', status: 'rechazado', total_amount: 999999, budget_item_id: 'i_cancha' },
    { expense_date: '2026-10-28', status: 'pagado', total_amount: 777777, budget_item_id: 'i_cancha' }, // otro mes
  ];
  const result = computeBudgetStatus({
    items,
    selection: { i_cancha: 1, i_arb: 4 },
    expenses,
    month: '2026-11',
  });

  assert.equal(result.rows.length, 2);
  const cancha = result.rows.find((r) => r.item.id === 'i_cancha');
  assert.equal(cancha.budgeted, 800000);
  assert.equal(cancha.spent, 800000);
  assert.equal(cancha.remaining, 0);
  assert.equal(cancha.over, false);
  assert.equal(cancha.progress, 100);

  const arb = result.rows.find((r) => r.item.id === 'i_arb');
  assert.equal(arb.budgeted, 400000);
  assert.equal(arb.spent, 450000);
  assert.equal(arb.spentQuantity, 3);
  assert.equal(arb.remaining, -50000);
  assert.equal(arb.over, true);

  assert.deepEqual(result.outOfBudget, { amount: 85000, count: 2 });
  assert.equal(result.totals.budgeted, 1200000);
  assert.equal(result.totals.spent, 1250000);
  assert.equal(result.totals.remaining, -50000);
  assert.equal(result.totals.over, true);
  assert.equal(result.totals.spentAll, 1335000);
});

test('computeBudgetStatus with an empty selection puts all month spending out of budget', () => {
  const result = computeBudgetStatus({
    items,
    selection: {},
    expenses: [{ expense_date: '2026-11-05', status: 'pagado', total_amount: 100, budget_item_id: 'i_cancha' }],
    month: '2026-11',
  });
  assert.deepEqual(result.rows, []);
  assert.deepEqual(result.outOfBudget, { amount: 100, count: 1 });
  assert.equal(result.totals.budgeted, 0);
  assert.equal(result.totals.remaining, 0);
  assert.equal(result.totals.progress, 0);
});

test('summarizeCollections adds expected vs collected for requests created in the month', () => {
  const requests = [
    { createDate: '2026-11-01', status: 'paid', totalAmount: 100000 }, // legacy paid, no paidAmount
    { createDate: '2026-11-03', status: 'partial', totalAmount: 100000, paidAmount: 40000 },
    { createDate: '2026-11-04', status: 'pending', totalAmount: 100000, paidAmount: 0 },
    { createDate: '2026-11-05', status: 'canceled', totalAmount: 100000, paidAmount: 0 },
    { createDate: '2026-10-05', status: 'paid', totalAmount: 100000 },
  ];
  const result = summarizeCollections(requests, '2026-11');
  assert.equal(result.count, 3);
  assert.equal(result.expected, 300000);
  assert.equal(result.collected, 140000);
  assert.equal(result.pending, 160000);
  assert.ok(Math.abs(result.progress - 46.666) < 0.01);
  assert.deepEqual(summarizeCollections([], '2026-11').expected, 0);
});
