import test from 'node:test';
import assert from 'node:assert/strict';

/* eslint-disable import/extensions */
import {
  clubOnly,
  trackPlan,
  rowsToPlan,
  planTotals,
  planToRows,
  shiftMonth,
  roundMoney,
  findConcept,
  closedMonths,
  foreignConcept,
  expenseDateFor,
  PLAYER_CHARGES,
  adjustProposal,
  proposalTotals,
  incomeMovements,
  monthlyAverages,
  proposeFromPlan,
  expenseMovements,
  tournamentsAside,
  proposeFromHistory,
  proposedExpenseTotal,
} from './budget-logic.js';
/* eslint-enable import/extensions */

const item = (id, category, name, over) => ({
  id,
  category,
  name,
  unit_cost: 1000,
  is_active: true,
  workspace_id: 'ws',
  ...over,
});
const NORTE = item('norte', 'Cancha', 'Sede Norte');
const DT = item('dt', 'Entrenador', 'Pago Entrenadores');
const CUOTA = item('cuota', PLAYER_CHARGES, 'Entrenos', { kind: 'income' });
const ITEMS = [NORTE, DT, CUOTA];

const expense = (over) => ({
  category: 'Cancha',
  subcategory: '',
  total_amount: 100000,
  status: 'pagado',
  workspace_id: 'ws',
  ...over,
});

test('months: shift across years; the current month is never a base', () => {
  assert.equal(shiftMonth('2027-01', -1), '2026-12');
  assert.deepEqual(closedMonths('2027-01', '2026-12'), ['2026-11', '2026-10', '2026-09']);
  assert.deepEqual(closedMonths('2026-06', '2026-12', 1), ['2026-05']);
});

test('rowsToPlan uses the price of the month, or the catalog price for old rows', () => {
  const rows = [
    { item_id: 'norte', quantity: 4, unit_cost: 500 },
    { item_id: 'dt', quantity: 1 },
    { item_id: 'unknown', quantity: 1 },
  ];
  const plan = rowsToPlan(rows, ITEMS);
  assert.deepEqual(plan, {
    norte: { quantity: 4, unit_cost: 500 },
    dt: { quantity: 1, unit_cost: 1000 },
  });
  assert.deepEqual(planToRows({ ...plan, dt: { quantity: 0, unit_cost: 1 } }), [
    { item_id: 'norte', quantity: 4, unit_cost: 500 },
    { item_id: 'dt', quantity: 0 },
  ]);
});

test('planTotals splits income from expenses and groups them in blocks', () => {
  const plan = {
    norte: { quantity: 2, unit_cost: 10 },
    dt: { quantity: 1, unit_cost: 5 },
    cuota: { quantity: 3, unit_cost: 100 },
  };
  const totals = planTotals(ITEMS, plan);
  assert.equal(totals.income, 300);
  assert.equal(totals.expense, 25);
  assert.equal(totals.blocks.operation, 25);
});

test('trackPlan links by item or name; the rest stays in its category', () => {
  const plan = {
    norte: { quantity: 1, unit_cost: 150000 },
  };
  const movements = expenseMovements([
    expense({ budget_item_id: 'norte' }),
    expense({ subcategory: 'sede  NORTE' }),
    expense({ subcategory: 'Amistoso' }),
    expense({ category: 'Multas' }),
    expense({ status: 'rechazado' }),
  ]);
  const { categories, totals } = trackPlan({ items: ITEMS, plan, movements });
  const byName = Object.fromEntries(categories.map((row) => [row.category, row]));
  assert.equal(byName.Cancha.concepts[0].actual, 200000);
  assert.deepEqual(byName.Cancha.loose, { amount: 100000, count: 1 });
  assert.equal(byName.Cancha.actual, 300000);
  assert.equal(byName.Cancha.over, true);
  assert.equal(byName.Multas.planned, 0);
  assert.equal(totals.actual, 400000);
  assert.equal(totals.remaining, -250000);
});

test('incomeMovements: canceled charges and voided incomes do not count', () => {
  const movements = incomeMovements({
    paymentRequests: [
      { category: 'Entrenos', status: 'partial', paid: 50 },
      { category: 'Entrenos', status: 'canceled', paid: 50 },
      { category: 'Sansiones', status: 'pending', paid: 0 },
    ],
    incomes: [
      { category: 'Patrocinio', amount: 10 },
      { category: 'Rifa', amount: 10, voided: true },
    ],
    amountOf: (request) => request.paid,
  });
  assert.deepEqual(
    movements.map((row) => [row.category, row.name, row.amount]),
    [
      [PLAYER_CHARGES, 'Entrenos', 50],
      ['Patrocinio', 'Patrocinio', 10],
    ]
  );
});

test('proposeFromHistory averages what repeats and sets one-offs apart', () => {
  const month = (rows) => expenseMovements(rows);
  const lines = proposeFromHistory({
    kind: 'expense',
    items: ITEMS,
    months: [
      month([
        expense({ subcategory: 'Sede Norte', total_amount: 300000 }),
        expense({ subcategory: 'Sede Norte', total_amount: 300000 }),
        expense({ category: 'Otros', subcategory: 'Regalos', total_amount: 40100 }),
      ]),
      month([expense({ subcategory: 'sede norte', total_amount: 200000 })]),
      [],
    ],
  });
  assert.deepEqual(
    lines.map((line) => [line.itemId, line.name, line.unit_cost, line.recurring]),
    [
      ['norte', 'Sede Norte', 400000, true],
      [null, 'Regalos', 40000, false],
    ]
  );
});

test('proposeFromHistory keeps quantities: linked expenses and players who pay', () => {
  const linked = expenseMovements([
    expense({ budget_item_id: 'norte', budget_quantity: 4, total_amount: 1000000 }),
  ]);
  const [cancha] = proposeFromHistory({ kind: 'expense', items: ITEMS, months: [linked] });
  assert.deepEqual([cancha.quantity, cancha.unit_cost], [4, 250000]);

  const paid = (count) =>
    incomeMovements({
      paymentRequests: Array.from({ length: count }, () => ({ category: 'Entrenos' })),
      incomes: [],
      amountOf: () => 120000,
    });
  const [cuota] = proposeFromHistory({
    kind: 'income',
    items: ITEMS,
    months: [paid(44), paid(46)],
  });
  assert.deepEqual([cuota.itemId, cuota.quantity, cuota.unit_cost], ['cuota', 45, 120000]);
});

test('proposeFromPlan skips archived concepts; adjustProposal leaves income alone', () => {
  const old = item('old', 'Otros', 'Viejo', { is_active: false });
  const plan = {
    norte: { quantity: 2, unit_cost: 200000 },
    cuota: { quantity: 10, unit_cost: 100000 },
    old: { quantity: 1, unit_cost: 5 },
  };
  const lines = adjustProposal(proposeFromPlan([...ITEMS, old], plan), 0.1);
  assert.deepEqual(
    lines.map((line) => [line.itemId, line.unit_cost]),
    [
      ['norte', 220000],
      ['cuota', 100000],
    ]
  );
  assert.equal(proposalTotals(lines).expense, 440000);
  assert.equal(proposalTotals(lines).income, 1000000);
});

test('monthlyAverages ignores empty months; amounts are never rounded to zero', () => {
  const rows = expenseMovements([expense({ subcategory: 'Sede Norte' }), expense({})]);
  const averages = monthlyAverages({ items: ITEMS, months: [rows, []] });
  assert.equal(averages.byItem.norte, 100000);
  assert.equal(averages.byCategory.Cancha, 200000);
  assert.equal(roundMoney(200), 1000);
  assert.equal(roundMoney(123456), 120000);
});

test('tournaments stay out of the club month: linked rows and the Torneos category', () => {
  const expenses = [
    expense({}),
    expense({ category: 'Transporte', tournament_id: 't1' }),
    expense({ category: 'Torneos' }),
    expense({ category: 'Torneos', status: 'rechazado' }),
  ];
  const charges = [
    { category: 'Entrenos', paid: 10 },
    { category: 'Torneos', tournamentId: 't1', paid: 20 },
    { category: 'Torneos', tournamentId: 't1', paid: 20, status: 'canceled' },
    { id: 'suelto', category: 'Torneos', tournamentId: null, paid: 5 },
  ];
  assert.equal(clubOnly(expenses).length, 1);
  assert.deepEqual(
    clubOnly(charges).map((row) => row.category),
    ['Entrenos']
  );
  const { looseCharges, ...aside } = tournamentsAside({
    expenses,
    paymentRequests: charges,
    amountOf: (row) => row.paid,
  });
  assert.deepEqual(aside, { spent: 200000, received: 25, unlinked: 1 });
  assert.deepEqual(
    looseCharges.map((row) => row.id),
    ['suelto']
  );
});

test('with a category filter, a concept of another category is never written', () => {
  const mine = item('mine', PLAYER_CHARGES, 'Torneo', { kind: 'income', workspace_id: 'B' });
  const theirs = item('theirs', PLAYER_CHARGES, 'Mensualidad', {
    kind: 'income',
    workspace_id: 'A',
  });
  const items = [theirs, mine];
  // Los cobros de B se llaman como el concepto de A: la propuesta lo enlaza por nombre.
  const billed = incomeMovements({
    paymentRequests: [{ category: 'mensualidad', group: 'B' }],
    incomes: [],
    amountOf: () => 90000,
  });
  const lines = proposeFromHistory({ kind: 'income', items, months: [billed] });
  assert.equal(lines[0].itemId, 'theirs');
  assert.equal(foreignConcept({ lines, items, workspaceId: 'B' }), theirs);
  assert.equal(foreignConcept({ lines, items, workspaceId: 'A' }), null);
  assert.equal(foreignConcept({ lines, items, workspaceId: '' }), null);

  // Agregar a mano un nombre que ya es de otra categoría; uno nuevo sí se puede.
  const typed = (name) => [{ kind: 'income', category: PLAYER_CHARGES, name }];
  assert.equal(foreignConcept({ lines: typed(' MENSUALIDAD '), items, workspaceId: 'B' }), theirs);
  assert.equal(foreignConcept({ lines: typed('Otra'), items, workspaceId: 'B' }), null);
});

test('findConcept prefers the active concept and keeps income apart from expenses', () => {
  const old = item('old', 'Otros', 'Aseo', { is_active: false });
  const now = item('now', 'Otros', 'aseo');
  const find = (items, kind) => findConcept(items, { kind, category: 'Otros', name: 'Aseo' });
  assert.equal(find([old, now], 'expense'), now);
  assert.equal(find([old], 'expense'), old);
  assert.equal(find([old, now], 'income'), null);
});

test('exact charges keep the billed total', () => {
  const lines = (amounts) =>
    proposeFromHistory({
      kind: 'income',
      items: ITEMS,
      exact: true,
      months: [
        incomeMovements({
          paymentRequests: amounts.map((totalAmount) => ({ category: 'Entrenos', totalAmount })),
          incomes: [],
          amountOf: (request) => request.totalAmount,
        }),
      ],
    }).map((line) => [line.quantity, line.unit_cost]);
  assert.deepEqual(lines(Array(45).fill(125000)), [[45, 125000]]);
  assert.deepEqual(lines([100000, 125000]), [[2, 112500]]);
  assert.deepEqual(lines([100000, 125000, 125000]), [[1, 350000]]);
});

test('proposedExpenseTotal never replaces a total typed by hand', () => {
  const base = { price: 80000, quantity: 2 };
  assert.equal(proposedExpenseTotal({ ...base, total: 0, proposed: 0 }), 160000);
  assert.equal(proposedExpenseTotal({ ...base, total: 80000, proposed: 80000 }), 160000);
  assert.equal(proposedExpenseTotal({ ...base, total: 95000, proposed: 80000 }), null);
  assert.equal(proposedExpenseTotal({ total: 0, proposed: 0, quantity: 1 }), null);
});

test('expenseDateFor: the last day of a past month, otherwise today', () => {
  assert.equal(expenseDateFor('2026-09', '2026-12-30'), '2026-09-30');
  assert.equal(expenseDateFor('2028-02', '2028-03-01'), '2028-02-29');
  assert.equal(expenseDateFor('2026-12', '2026-12-30'), '2026-12-30');
  assert.equal(expenseDateFor('2027-01', '2026-12-30'), '2026-12-30');
  assert.equal(expenseDateFor(null, '2026-12-30'), '2026-12-30');
});
