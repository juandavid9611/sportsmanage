import test from 'node:test';
import assert from 'node:assert/strict';

// eslint-disable-next-line import/extensions
import { trackPlan, planTotals } from './budget-logic.js';
/* eslint-disable import/extensions */
import {
  lineError,
  percentOf,
  chargePaid,
  upsertLine,
  profitColor,
  spentByLine,
  newOtherCost,
  adoptLineIds,
  playerOptions,
  isLocalLineId,
  statusPayload,
  draftToBudget,
  canOfferDelete,
  chargedUserIds,
  chargesPayload,
  draftToPayload,
  newLocalLineId,
  toggleSelected,
  chargePayeeName,
  computeExpected,
  otherCostsTotal,
  removeOtherCost,
  updateOtherCost,
  UNASSIGNED_COST,
  costSuggestions,
  togglePerPlayer,
  priceToBreakEven,
  chargesFormError,
  selectionSummary,
  toggleAllVisible,
  quickBudgetError,
  quickBudgetLines,
  translateMessage,
  summaryMovements,
  lineExpectedTotal,
  tournamentToDraft,
  chargeStatusOption,
  quickBudgetSummary,
  chargesResultCounts,
  tournamentFormError,
  newTournamentPayload,
  tournamentLineOptions,
  tournamentExpenseHref,
  tournamentStatusOption,
  initialTournamentSelection,
  financeTournamentsErrorMessage,
} from './finance-tournament-logic.js';
/* eslint-enable import/extensions */

const DANIEL_LINES = [
  { id: 'ftl_1', name: 'Inscripción', category: 'Torneos', amount: 5000000, per_player: false },
  { id: 'ftl_2', name: 'DT', category: 'Entrenador', amount: 1000000, per_player: false },
  { id: 'ftl_3', name: 'Uniformes', category: 'Indumentaria', amount: 50000, per_player: true },
];

const TOURNAMENT = {
  id: 'ftn_1',
  name: 'Lichi Cup',
  workspace_id: 'ws1',
  start_date: '2026-12-01',
  end_date: null,
  status: 'planeado',
  expected_players: 30,
  price_per_player: 200000,
  notes: null,
  lines: DANIEL_LINES,
  revision: 3,
};

test("Daniel's example: 30 x 200.000, costs 7.500.000, profit -1.500.000, break-even 250.000", () => {
  const expected = computeExpected({ pricePerPlayer: 200000, lines: DANIEL_LINES, players: 30 });
  assert.equal(expected.income, 6000000);
  assert.deepEqual(
    expected.lines.map((line) => line.expected_total),
    [5000000, 1000000, 1500000]
  );
  assert.equal(expected.costs, 7500000);
  assert.equal(expected.profit, -1500000);
  assert.equal(expected.breakEvenPrice, 250000);
});

test('break-even rounds up to the unit and is null without players; decimals do not drift', () => {
  const lines = [{ amount: 1000000, per_player: false }];
  assert.equal(computeExpected({ pricePerPlayer: 0, lines, players: 3 }).breakEvenPrice, 333334);
  assert.equal(computeExpected({ pricePerPlayer: 10, lines, players: 0 }).breakEvenPrice, null);
  assert.equal(computeExpected({ pricePerPlayer: 10, lines: [], players: 0 }).income, 0);
  const cents = computeExpected({
    pricePerPlayer: 0.1,
    lines: [{ amount: 0.2, per_player: true }],
    players: 3,
  });
  assert.equal(cents.income, 0.3);
  assert.equal(cents.costs, 0.6);
  assert.equal(lineExpectedTotal({ amount: 50000, per_player: true }, '30'), 1500000);
});

test('draft round-trip: existing lines keep their id, new ones go without it; status is apart', () => {
  const draft = tournamentToDraft(TOURNAMENT);
  assert.equal(draft.expectedPlayers, 30);
  assert.equal(draft.endDate, '');
  const withNew = {
    ...draft,
    lines: upsertLine(draft.lines, {
      id: newLocalLineId(),
      name: ' Árbitro ',
      category: 'Arbitraje',
      amount: 300000,
      per_player: false,
      notes: '',
    }),
  };
  const payload = draftToPayload(withNew);
  assert.equal(payload.revision, 3);
  assert.equal(payload.workspace_id, 'ws1');
  assert.equal(payload.end_date, null);
  assert.equal('status' in payload, false);
  assert.deepEqual(
    payload.lines.map((line) => line.id),
    ['ftl_1', 'ftl_2', 'ftl_3', undefined]
  );
  assert.equal(payload.lines[3].name, 'Árbitro');
  assert.equal('notes' in payload.lines[3], false);
  assert.deepEqual(statusPayload(TOURNAMENT, 'cerrado'), { revision: 3, status: 'cerrado' });
});

test('tournament form validation', () => {
  const ok = { name: 'Copa', expectedPlayers: 30, pricePerPlayer: 200000 };
  assert.equal(tournamentFormError(ok), null);
  assert.equal(tournamentFormError({ ...ok, pricePerPlayer: 0 }), null);
  assert.equal(tournamentFormError({ ...ok, name: '  ' }), 'label_finance_tournament_err_name');
  assert.equal(
    tournamentFormError({ ...ok, expectedPlayers: 2.5 }),
    'label_finance_tournament_err_players'
  );
  assert.equal(
    tournamentFormError({ ...ok, expectedPlayers: -1 }),
    'label_finance_tournament_err_players'
  );
  assert.equal(
    tournamentFormError({ ...ok, pricePerPlayer: 10.123 }),
    'label_finance_tournament_err_price_decimals'
  );
  assert.equal(
    tournamentFormError({ ...ok, startDate: '2026-12-10', endDate: '2026-12-01' }),
    'label_finance_tournament_err_end_before_start'
  );
});

test('new tournament payload only sends optional fields when filled', () => {
  assert.deepEqual(
    newTournamentPayload({ name: ' Copa ', expectedPlayers: '30', pricePerPlayer: 200000 }),
    { name: 'Copa', expected_players: 30, price_per_player: 200000, lines: [] }
  );
  assert.deepEqual(
    newTournamentPayload({
      name: 'Copa',
      expectedPlayers: 0,
      pricePerPlayer: 0,
      workspaceId: 'ws1',
      startDate: '2026-12-01',
      endDate: '2026-12-20',
    }),
    {
      name: 'Copa',
      expected_players: 0,
      price_per_player: 0,
      lines: [],
      workspace_id: 'ws1',
      start_date: '2026-12-01',
      end_date: '2026-12-20',
    }
  );
});

test("quick budget (Nuevo torneo): Daniel's costs become fixed lines and give the break-even", () => {
  const form = {
    name: 'Copa',
    startDate: '2026-12-01',
    tournamentCost: 5000000,
    coachCost: 1000000,
    otherCosts: [
      { id: 'o1', description: ' Arbitraje ', amount: 900000 },
      { id: 'o2', description: 'Transporte', amount: 600000 },
      { id: 'o3', description: '', amount: 0 }, // empty row: ignored
    ],
    expectedPlayers: 30,
    pricePerPlayer: 200000,
  };
  assert.deepEqual(quickBudgetLines(form), [
    { name: 'Inscripción del torneo', category: 'Torneos', amount: 5000000, per_player: false },
    { name: 'DT', category: 'Entrenador', amount: 1000000, per_player: false },
    { name: 'Arbitraje', category: 'Otros', amount: 900000, per_player: false },
    { name: 'Transporte', category: 'Otros', amount: 600000, per_player: false },
  ]);
  assert.equal(otherCostsTotal(form.otherCosts), 1500000);
  assert.deepEqual(quickBudgetSummary(form), {
    costs: 7500000,
    breakEvenPrice: 250000,
    income: 6000000,
    profit: -1500000,
  });
  assert.deepEqual(
    quickBudgetLines({ ...form, coachCost: 0, otherCosts: [] }).map((l) => l.name),
    ['Inscripción del torneo']
  );
  assert.equal(quickBudgetSummary({ ...form, expectedPlayers: 0 }).breakEvenPrice, null);
  assert.equal(newTournamentPayload(form).lines.length, 4);
  assert.equal(quickBudgetError(form), null);
  assert.equal(
    quickBudgetError({ ...form, coachCost: -5 }),
    'label_finance_tournament_err_quick_coach_cost'
  );
  assert.deepEqual(
    quickBudgetError({ ...form, otherCosts: [{ id: 'x', description: 'Bus', amount: 10.555 }] }),
    { key: 'label_finance_tournament_err_other_amount', values: { index: 1 } }
  );
  assert.deepEqual(
    quickBudgetError({ ...form, otherCosts: [{ id: 'x', description: '  ', amount: 1000 }] }),
    { key: 'label_finance_tournament_err_other_description', values: { index: 1 } }
  );
  assert.equal(quickBudgetError({ ...form, name: '' }), 'label_finance_tournament_err_name');
});

test('other costs list helpers', () => {
  const a = newOtherCost();
  const b = newOtherCost();
  assert.notEqual(a.id, b.id);
  let list = [a, b];
  list = updateOtherCost(list, b.id, { description: 'Hotel', amount: 300000 });
  assert.deepEqual(list[1], { id: b.id, description: 'Hotel', amount: 300000 });
  assert.equal(list[0].amount, 0);
  list = removeOtherCost(list, a.id);
  assert.deepEqual(
    list.map((row) => row.id),
    [b.id]
  );
  assert.equal(otherCostsTotal([{ amount: 0.1 }, { amount: 0.2 }]), 0.3);
});

test('line validation and list helpers', () => {
  const categories = ['Torneos', 'Entrenador'];
  const line = { name: 'DT', category: 'Entrenador', amount: 1000000 };
  assert.equal(lineError(line, categories), null);
  assert.equal(
    lineError({ ...line, name: ' ' }, categories),
    'label_finance_tournament_err_line_name'
  );
  assert.equal(
    lineError({ ...line, category: 'Comida' }, categories),
    'label_finance_tournament_err_line_category'
  );
  assert.equal(
    lineError({ ...line, amount: 0 }, categories),
    'label_finance_tournament_err_amount'
  );
  assert.equal(
    lineError({ ...line, amount: 1.005 }, categories),
    'label_finance_tournament_err_decimals'
  );
  assert.equal(isLocalLineId(newLocalLineId()), true);
  assert.equal(isLocalLineId('ftl_1'), false);
  const edited = upsertLine(DANIEL_LINES, { ...DANIEL_LINES[1], amount: 1200000 });
  assert.equal(edited.length, 3);
  assert.equal(edited[1].amount, 1200000);
});

test('real side helpers', () => {
  assert.equal(percentOf(50, 200), 25);
  assert.equal(percentOf(300, 200), 100);
  assert.equal(percentOf(0, 0), 0);
  assert.equal(percentOf(5, 0), 100);
  const summary = {
    expected: { lines: [{ id: 'ftl_1', spent: 100, paid: 50, expenses_count: 2 }] },
  };
  assert.deepEqual(spentByLine(summary), { ftl_1: { spent: 100, paid: 50, count: 2 } });
  assert.equal(profitColor(-1), 'error.main');
  assert.equal(profitColor(1), 'success.main');
  assert.equal(profitColor(0), 'text.primary');
  assert.equal(canOfferDelete({ real: { charges_count: 0, expenses_count: 0 } }), true);
  assert.equal(canOfferDelete({ real: { charges_count: 1, expenses_count: 0 } }), false);
  assert.equal(canOfferDelete(undefined), false);
  assert.equal(
    tournamentStatusOption('cerrado').labelKey,
    'label_finance_tournament_status_closed'
  );
  assert.equal(tournamentStatusOption(undefined).value, 'planeado');
});

const USERS = [
  { id: 'u3', name: 'Zoe', email: 'z@x.co', memberships: [{ workspace_id: 'ws2' }] },
  { id: 'u1', name: 'Ana', email: 'ana@x.co', memberships: [{ workspace_id: 'ws1' }] },
  {
    id: 'u2',
    name: 'Beto',
    email: 'b@x.co',
    memberships: [{ workspace_id: 'ws1' }, { workspace_id: 'ws2' }],
  },
  { id: 'u4', name: 'Sin categoría', email: 's@x.co', memberships: [] },
];

test('player options: club users with a category, filter by category and text, sorted', () => {
  assert.deepEqual(
    playerOptions(USERS).map((u) => u.id),
    ['u1', 'u2', 'u3']
  );
  assert.deepEqual(
    playerOptions(USERS, { workspaceId: 'ws2' }).map((u) => u.id),
    ['u2', 'u3']
  );
  assert.deepEqual(
    playerOptions(USERS, { query: 'ANA@' }).map((u) => u.id),
    ['u1']
  );
});

test('selection helpers: toggle, select all visible except already charged, summary', () => {
  const charged = chargedUserIds([
    { userId: 'u1', status: 'pending' },
    { userId: 'u2', status: 'canceled' },
  ]);
  assert.deepEqual([...charged], ['u1']);
  let selected = toggleSelected(new Set(), 'u2');
  assert.deepEqual([...selected], ['u2']);
  selected = toggleSelected(selected, 'u2');
  assert.equal(selected.size, 0);
  selected = toggleAllVisible(new Set(), ['u1', 'u2', 'u3'], charged);
  assert.deepEqual([...selected].sort(), ['u2', 'u3']);
  selected = toggleAllVisible(selected, ['u1', 'u2', 'u3'], charged);
  assert.equal(selected.size, 0);
  assert.deepEqual(selectionSummary({ selected: 12, alreadyCharged: 3, expected: 30 }), {
    total: 15,
    expected: 30,
    over: false,
    missing: 15,
  });
  assert.equal(selectionSummary({ selected: 31, alreadyCharged: 0, expected: 30 }).over, true);
});

test('charges payload, validation and result counts', () => {
  const form = {
    userIds: new Set(['u1', 'u2']),
    dueDate: '2026-12-15',
    allowInstallments: false,
    maxInstallments: 3,
    workspaceId: 'ws1',
  };
  assert.equal(chargesFormError(form), null);
  assert.deepEqual(chargesPayload(form), {
    user_ids: ['u1', 'u2'],
    due_date: '2026-12-15',
    allow_installments: false,
    workspace_id: 'ws1',
  });
  assert.equal(chargesPayload({ ...form, allowInstallments: true }).max_installments, 3);
  assert.equal(
    chargesFormError({ ...form, userIds: new Set() }),
    'label_finance_tournament_err_charges_players'
  );
  assert.equal(
    chargesFormError({ ...form, workspaceId: '' }),
    'label_finance_tournament_err_charges_category'
  );
  assert.equal(
    chargesFormError({ ...form, dueDate: '' }),
    'label_finance_tournament_err_charges_due_date'
  );
  assert.equal(
    chargesFormError({ ...form, allowInstallments: true, maxInstallments: 1 }),
    'label_finance_tournament_err_charges_installments'
  );
  assert.deepEqual(
    chargesResultCounts({
      created: [{}, {}],
      skipped: [
        { reason: 'already_charged' },
        { reason: 'not_member' },
        { reason: 'user_not_found' },
      ],
      errors: [{}],
    }),
    { created: 2, alreadyCharged: 1, notMember: 1, userNotFound: 1, errors: 1 }
  );
});

test('charge list helpers', () => {
  assert.equal(chargeStatusOption('paid').labelKey, 'label_finance_tournament_charge_paid');
  assert.equal(chargeStatusOption('weird').labelKey, null);
  assert.equal(chargeStatusOption('weird').label, 'weird');
  assert.equal(chargePaid({ status: 'paid', totalAmount: 200000, paidAmount: null }), 200000);
  assert.equal(chargePaid({ status: 'partial', totalAmount: 200000, paidAmount: 50000 }), 50000);
  assert.equal(chargePaid({ status: 'pending', totalAmount: 200000 }), 0);
});

test('expense form: tournament/line options and initial selection', () => {
  const tournaments = [TOURNAMENT, { id: 'ftn_2', lines: [] }];
  assert.equal(tournamentLineOptions(tournaments, 'ftn_1').length, 3);
  assert.deepEqual(tournamentLineOptions(tournaments, 'nope'), []);
  assert.equal(
    tournamentExpenseHref('/dashboard/finanzas/new', 'ftn_1', 'ftl_2'),
    '/dashboard/finanzas/new?tournament_id=ftn_1&tournament_line_id=ftl_2'
  );
  assert.equal(
    tournamentExpenseHref('/dashboard/finanzas/new', 'ftn_1'),
    '/dashboard/finanzas/new?tournament_id=ftn_1'
  );
  assert.deepEqual(
    initialTournamentSelection({
      expense: { tournament_id: 'ftn_1', tournament_line_id: 'ftl_9' },
      query: { tournament_id: 'ftn_2' },
      tournaments,
    }),
    { tournamentId: 'ftn_1', lineId: 'ftl_9' }
  );
  assert.deepEqual(
    initialTournamentSelection({
      query: { tournament_id: 'ftn_1', tournament_line_id: 'ftl_2' },
      tournaments,
    }),
    { tournamentId: 'ftn_1', lineId: 'ftl_2' }
  );
  assert.deepEqual(
    initialTournamentSelection({
      query: { tournament_id: 'ftn_1', tournament_line_id: 'x' },
      tournaments,
    }),
    { tournamentId: 'ftn_1', lineId: '' }
  );
  assert.deepEqual(initialTournamentSelection({ query: { tournament_id: 'gone' }, tournaments }), {
    tournamentId: '',
    lineId: '',
  });
  // the list has not loaded yet: keep what the URL says
  assert.deepEqual(
    initialTournamentSelection({ query: { tournament_id: 'ftn_1' }, tournaments: [] }),
    { tournamentId: 'ftn_1', lineId: '' }
  );
});

test('translateMessage resolves plain keys and { key, values }', () => {
  const t = (key, values) => (values ? `${key}:${JSON.stringify(values)}` : key);
  assert.equal(translateMessage(t, 'k'), 'k');
  assert.equal(translateMessage(t, { key: 'k', values: { a: 1 } }), 'k:{"a":1}');
  assert.equal(translateMessage(t, null), '');
});

test('a 503 (table not deployed) gets a clear message', () => {
  const t = (key) => key;
  assert.equal(
    financeTournamentsErrorMessage({ status: 503, message: 'x' }, t),
    'label_finance_tournament_err_not_deployed'
  );
  assert.equal(financeTournamentsErrorMessage({ status: 500, message: 'Boom' }, t), 'Boom');
  assert.equal(financeTournamentsErrorMessage(undefined, t), 'label_finance_tournament_err_load');
});

test('chargePayeeName: nombre actual del usuario, nunca el correo si hay nombre', () => {
  const users = new Map([
    ['u1', { id: 'u1', name: 'Ana Pérez' }],
    ['u2', { id: 'u2', name: '' }],
  ]);
  const charge = (id, name) => ({ paymentRequestTo: { id, name, email: `${id}@mail.co` } });
  // Cobro viejo con el correo guardado como nombre: se muestra el nombre del usuario.
  assert.equal(chargePayeeName(charge('u1', 'u1@mail.co'), users), 'Ana Pérez');
  // Usuario sin nombre: el nombre guardado en el cobro.
  assert.equal(chargePayeeName(charge('u2', 'Beto Ruiz'), users), 'Beto Ruiz');
  // Usuario que no está en la lista (otro club, borrado): el nombre guardado.
  assert.equal(chargePayeeName(charge('u9', 'Carla Gómez'), users), 'Carla Gómez');
  // Sin ningún nombre: el correo como último recurso.
  assert.equal(chargePayeeName(charge('u9', ''), users), 'u9@mail.co');
  assert.equal(chargePayeeName({}, users), '');
});

test('a tournament as a budget: players x price, per-player costs and the real side', () => {
  const draft = {
    expectedPlayers: 20,
    pricePerPlayer: 100000,
    lines: [
      { id: 'a', name: 'Inscripción', category: 'Torneos', amount: 1000000, per_player: false },
      { id: 'b', name: 'Uniformes', category: 'Indumentaria', amount: 30000, per_player: true },
    ],
  };
  const { items, plan } = draftToBudget(draft, 'Jugadores');
  assert.deepEqual(plan.players, { quantity: 20, unit_cost: 100000 });
  assert.deepEqual(plan.b, { quantity: 20, unit_cost: 30000 });
  const totals = planTotals(items, plan);
  assert.deepEqual([totals.income, totals.expense], [2000000, 1600000]);
  assert.deepEqual([totals.blocks.competition, totals.blocks.gear], [1000000, 600000]);

  const movements = summaryMovements({
    expected: { lines: [{ id: 'a', category: 'Torneos', spent: 900000 }] },
    real: { collected: 500000, unassigned_spent: 50000 },
  });
  const tracked = trackPlan({ items: items.slice(1), plan, movements: movements.expense });
  assert.equal(tracked.totals.actual, 950000);
  assert.equal(tracked.categories.find((row) => row.category === UNASSIGNED_COST).actual, 50000);
  assert.equal(movements.income[0].amount, 500000);
});

test('priceToBreakEven rounds up to thousands', () => {
  const lines = [{ amount: 3240000 }];
  assert.equal(priceToBreakEven({ expectedPlayers: 22, pricePerPlayer: 0, lines }), 148000);
  assert.equal(priceToBreakEven({ expectedPlayers: 0, pricePerPlayer: 0, lines }), 0);
});

test('togglePerPlayer keeps the total; without players it only changes the type', () => {
  const line = { id: 'a', amount: 600000, per_player: false };
  const each = togglePerPlayer(line, true, 20);
  assert.deepEqual([each.amount, each.per_player], [30000, true]);
  assert.equal(togglePerPlayer(each, false, 20).amount, 600000);
  assert.deepEqual(togglePerPlayer(line, true, 0), { ...line, per_player: true });
});

test('suggestions come from other tournaments; saved ids replace the local ones', () => {
  const rows = [
    { id: 't1', name: 'Actual', lines: [{ name: 'Propio', category: 'Torneos', amount: 1 }] },
    {
      id: 't2',
      name: 'Copa',
      lines: [
        { name: 'inscripcion', category: 'Torneos', amount: 5 },
        { name: 'Seguro', category: 'Torneos', amount: 7, per_player: true },
      ],
    },
  ];
  const draft = {
    lines: [
      { id: 'new_1', name: 'Inscripción' },
      { id: 'x', name: 'Otro' },
    ],
  };
  assert.deepEqual(costSuggestions(rows, draft, 't1', 'Torneos'), [
    { name: 'Seguro', unit_cost: 7, per_player: true, hint: 'Copa' },
  ]);
  const saved = { lines: [{ id: 'ftl_1' }, { id: 'x' }] };
  const now = { lines: [...draft.lines, { id: 'new_2', name: 'Nuevo' }] };
  assert.deepEqual(
    adoptLineIds(now, draft, saved).lines.map((line) => line.id),
    ['ftl_1', 'x', 'new_2']
  );
  // El diálogo se abrió cuando el costo aún tenía su id local: se actualiza el mismo, no se agrega otro.
  const { lines } = adoptLineIds(now, draft, saved);
  const local = draft.lines.find((line) => isLocalLineId(line.id));
  const edited = upsertLine(lines, { ...local, amount: 999 });
  assert.equal(edited.length, lines.length);
  assert.deepEqual([edited[0].id, edited[0].amount], ['ftl_1', 999]);
});
