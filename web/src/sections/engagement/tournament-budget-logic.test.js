import test from 'node:test';
import assert from 'node:assert/strict';

/* eslint-disable import/extensions */
import {
  percentOf,
  lineError,
  removeLine,
  upsertLine,
  spentByLine,
  isDraftDirty,
  budgetToDraft,
  isLocalLineId,
  chargesPayload,
  draftToPayload,
  newLocalLineId,
  computeExpected,
  chargesFormError,
  lineExpectedTotal,
  chargesResultCounts,
  tournamentLineOptions,
  tournamentChargesHref,
  tournamentExpenseHref,
  initialTournamentSelection,
} from './tournament-budget-logic.js';
/* eslint-enable import/extensions */

const DANIEL_LINES = [
  { id: 'tbl_1', name: 'Inscripción', category: 'Torneos', amount: 5000000, per_player: false },
  { id: 'tbl_2', name: 'DT', category: 'Entrenador', amount: 1000000, per_player: false },
  { id: 'tbl_3', name: 'Uniformes', category: 'Indumentaria', amount: 50000, per_player: true },
];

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

test('draft <-> payload: existing ids are sent back, new local lines go without id, notes trimmed', () => {
  const budget = {
    price_per_player: 200000,
    revision: 3,
    lines: DANIEL_LINES.map((l) => ({ ...l, notes: null })),
  };
  const draft = budgetToDraft(budget);
  assert.equal(draft.revision, 3);
  assert.equal(draft.pricePerPlayer, 200000);
  const localId = newLocalLineId();
  assert.ok(isLocalLineId(localId));
  const withNew = {
    ...draft,
    lines: [
      ...draft.lines,
      { id: localId, name: ' Arbitraje ', category: 'Arbitraje', amount: 300000, notes: ' 8 ' },
    ],
  };
  const payload = draftToPayload(withNew);
  assert.equal(payload.revision, 3);
  assert.deepEqual(
    payload.lines.map((l) => l.id),
    ['tbl_1', 'tbl_2', 'tbl_3', undefined]
  );
  assert.deepEqual(payload.lines[3], {
    name: 'Arbitraje',
    category: 'Arbitraje',
    amount: 300000,
    per_player: false,
    notes: '8',
  });
  assert.equal('notes' in payload.lines[0], false);
});

test('a tournament without budget becomes an empty draft', () => {
  assert.deepEqual(
    budgetToDraft({ configured: false, price_per_player: null, lines: [], revision: 0 }),
    {
      pricePerPlayer: 0,
      lines: [],
      revision: 0,
    }
  );
  assert.deepEqual(budgetToDraft(undefined), { pricePerPlayer: 0, lines: [], revision: 0 });
});

test('dirty only when price or lines change (not the revision)', () => {
  const budget = { price_per_player: 200000, revision: 2, lines: DANIEL_LINES };
  const draft = budgetToDraft(budget);
  assert.equal(isDraftDirty(draft, budget), false);
  assert.equal(isDraftDirty({ ...draft, revision: 9 }, budget), false);
  assert.equal(isDraftDirty({ ...draft, pricePerPlayer: 1 }, budget), true);
  assert.equal(isDraftDirty({ ...draft, lines: removeLine(draft.lines, 'tbl_2') }, budget), true);
});

test('line editing helpers and validation', () => {
  const categories = ['Torneos', 'Otros'];
  const edited = upsertLine(DANIEL_LINES, { ...DANIEL_LINES[1], amount: 1 });
  assert.equal(edited.length, 3);
  assert.equal(edited[1].amount, 1);
  assert.equal(upsertLine(DANIEL_LINES, { id: 'x', name: 'X' }).length, 4);
  assert.equal(
    lineError({ name: ' ', category: 'Otros', amount: 1 }, categories),
    'Escribí el nombre de la línea'
  );
  assert.equal(
    lineError({ name: 'X', category: 'Comida', amount: 1 }, categories),
    'Elegí una categoría de gasto'
  );
  assert.equal(
    lineError({ name: 'X', category: 'Otros', amount: 0 }, categories),
    'El monto debe ser mayor a cero'
  );
  assert.equal(
    lineError({ name: 'X', category: 'Otros', amount: 10.001 }, categories),
    'Máximo 2 decimales'
  );
  assert.equal(lineError({ name: 'X', category: 'Otros', amount: 10.01 }, categories), null);
});

test('bars and the per-line spend of the summary', () => {
  assert.equal(percentOf(150, 300), 50);
  assert.equal(percentOf(400, 300), 100);
  assert.equal(percentOf(0, 0), 0);
  assert.equal(percentOf(5, 0), 100);
  assert.deepEqual(spentByLine({ expected: { lines: [{ id: 'tbl_1', spent: 10, paid: 4 }] } }), {
    tbl_1: { spent: 10, paid: 4 },
  });
  assert.deepEqual(spentByLine(undefined), {});
});

test('charges dialog: payload, validation and the result counts', () => {
  assert.deepEqual(
    chargesPayload({ dueDate: '2026-12-15', allowInstallments: false, maxInstallments: 3 }),
    {
      due_date: '2026-12-15',
      allow_installments: false,
    }
  );
  assert.deepEqual(
    chargesPayload({ dueDate: '2026-12-15', allowInstallments: true, maxInstallments: '3' }),
    {
      due_date: '2026-12-15',
      allow_installments: true,
      max_installments: 3,
    }
  );
  assert.equal(chargesFormError({ dueDate: '' }), 'Elegí la fecha de vencimiento');
  assert.equal(
    chargesFormError({ dueDate: '2026-12-15', allowInstallments: true, maxInstallments: 1 }),
    'Las cuotas necesitan un máximo de 2 o más'
  );
  assert.equal(
    chargesFormError({ dueDate: '2026-12-15', allowInstallments: true, maxInstallments: 2 }),
    null
  );
  const counts = chargesResultCounts({
    created: [{}, {}],
    skipped: [
      { reason: 'already_charged' },
      { reason: 'no_user' },
      { reason: 'no_user' },
      { reason: 'user_not_found' },
    ],
    errors: [],
  });
  assert.deepEqual(counts, {
    created: 2,
    alreadyCharged: 1,
    noUser: 2,
    userNotFound: 1,
    errors: 0,
  });
  assert.deepEqual(chargesResultCounts(undefined), {
    created: 0,
    alreadyCharged: 0,
    noUser: 0,
    userNotFound: 0,
    errors: 0,
  });
});

test('links: charges list filtered by concept, new expense with tournament and line', () => {
  assert.equal(
    tournamentChargesHref('/dashboard/invoice', 'Lichi Cup'),
    '/dashboard/invoice?name=Torneo%20Lichi%20Cup'
  );
  assert.equal(
    tournamentExpenseHref('/dashboard/finanzas/new', 'trn1', 'tbl_2'),
    '/dashboard/finanzas/new?tournament_id=trn1&tournament_line_id=tbl_2'
  );
  assert.equal(
    tournamentExpenseHref('/dashboard/finanzas/new', 'trn1'),
    '/dashboard/finanzas/new?tournament_id=trn1'
  );
});

test('expense form: initial tournament and line from the expense or the URL', () => {
  const tournaments = [
    { tournament_id: 'trn1', lines: [{ id: 'tbl_1' }, { id: 'tbl_2' }] },
    { tournament_id: 'trn2', lines: [] },
  ];
  assert.deepEqual(
    tournamentLineOptions(tournaments, 'trn1').map((l) => l.id),
    ['tbl_1', 'tbl_2']
  );
  assert.deepEqual(tournamentLineOptions(tournaments, 'nope'), []);
  assert.deepEqual(
    initialTournamentSelection({
      expense: { tournament_id: 'trn2', tournament_line_id: null },
      query: { tournament_id: 'trn1' },
      tournaments,
    }),
    { tournamentId: 'trn2', lineId: '' }
  );
  assert.deepEqual(
    initialTournamentSelection({
      query: { tournament_id: 'trn1', tournament_line_id: 'tbl_2' },
      tournaments,
    }),
    { tournamentId: 'trn1', lineId: 'tbl_2' }
  );
  assert.deepEqual(
    initialTournamentSelection({
      query: { tournament_id: 'trn1', tournament_line_id: 'gone' },
      tournaments,
    }),
    { tournamentId: 'trn1', lineId: '' }
  );
  assert.deepEqual(initialTournamentSelection({ query: { tournament_id: 'other' }, tournaments }), {
    tournamentId: '',
    lineId: '',
  });
  // the list may still be loading: keep what the URL says
  assert.deepEqual(
    initialTournamentSelection({
      query: { tournament_id: 'trn1', tournament_line_id: 'tbl_9' },
      tournaments: [],
    }),
    {
      tournamentId: 'trn1',
      lineId: 'tbl_9',
    }
  );
  assert.deepEqual(initialTournamentSelection({ query: {}, tournaments }), {
    tournamentId: '',
    lineId: '',
  });
});
