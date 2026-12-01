import test from 'node:test';
import assert from 'node:assert/strict';

/* eslint-disable import/extensions */
import {
  clubToday,
  incomeToForm,
  incomeMonths,
  filterIncomes,
  incomePayload,
  isEditConflict,
  emptyIncomeForm,
  incomeFormError,
  incomeVsExpense,
  summarizeIncomes,
  INCOME_CATEGORIES,
} from './income-logic.js';
/* eslint-enable import/extensions */

const TODAY = '2026-12-01';
const VALID = {
  date: '2026-11-20',
  amount: 500000,
  bankAccountId: 'bac_1',
  category: 'Patrocinio',
  detail: ' Patrocinio tienda ',
  workspaceId: 'ws1',
};

test('form validation mirrors the API', () => {
  assert.equal(incomeFormError(VALID, TODAY), null);
  assert.equal(incomeFormError({ ...VALID, date: '' }, TODAY), 'label_income_error_date');
  assert.equal(incomeFormError({ ...VALID, date: '2026-12-02' }, TODAY), null); // tomorrow is fine
  assert.equal(
    incomeFormError({ ...VALID, date: '2026-12-05' }, TODAY),
    'label_income_error_future'
  );
  assert.equal(incomeFormError({ ...VALID, amount: 0 }, TODAY), 'label_income_error_amount');
  assert.equal(incomeFormError({ ...VALID, amount: 10.555 }, TODAY), 'label_income_error_decimals');
  assert.equal(
    incomeFormError({ ...VALID, bankAccountId: '' }, TODAY),
    'label_income_error_account'
  );
  assert.equal(
    incomeFormError({ ...VALID, category: 'Mensualidad' }, TODAY),
    'label_income_error_category'
  );
  assert.equal(incomeFormError({ ...VALID, detail: '  ' }, TODAY), 'label_income_error_detail');
  assert.equal(
    incomeFormError({ ...VALID, workspaceId: '' }, TODAY),
    'label_income_error_club_category'
  );
  assert.equal(INCOME_CATEGORIES.includes('Otros'), true);
});

test('payload and form round trip', () => {
  assert.deepEqual(incomePayload(VALID), {
    date: '2026-11-20',
    amount: 500000,
    bank_account_id: 'bac_1',
    category: 'Patrocinio',
    detail: 'Patrocinio tienda',
    workspace_id: 'ws1',
  });
  const income = {
    id: 'inc_1',
    date: '2026-11-20',
    amount: 500000,
    bank_account_id: 'bac_1',
    category: 'Rifa',
    detail: 'Rifa',
    workspace_id: 'ws1',
  };
  assert.deepEqual(incomeToForm(income), {
    date: '2026-11-20',
    amount: 500000,
    bankAccountId: 'bac_1',
    category: 'Rifa',
    detail: 'Rifa',
    workspaceId: 'ws1',
  });
  assert.equal(emptyIncomeForm(TODAY).date, TODAY);
});

const INCOMES = [
  {
    id: 'a',
    date: '2026-11-20',
    amount: 0.1,
    category: 'Rifa',
    bank_account_id: 'b1',
    workspace_id: 'ws1',
  },
  {
    id: 'b',
    date: '2026-11-02',
    amount: 0.2,
    category: 'Rifa',
    bank_account_id: 'b2',
    workspace_id: null,
  },
  { id: 'c', date: '2026-10-15', amount: 500, category: 'Patrocinio', bank_account_id: 'b1' },
  { id: 'd', date: '2026-10-16', amount: 999, category: 'Patrocinio', voided: true },
];

test('months, filters and totals (voided ones do not count)', () => {
  assert.deepEqual(incomeMonths(INCOMES), ['2026-11', '2026-10']);
  assert.deepEqual(
    filterIncomes(INCOMES, { month: '2026-11' }).map((i) => i.id),
    ['a', 'b']
  );
  assert.deepEqual(
    filterIncomes(INCOMES, { bankAccountId: 'b1', category: 'Rifa' }).map((i) => i.id),
    ['a']
  );
  assert.deepEqual(
    filterIncomes(INCOMES, { workspaceId: 'ws1' }).map((i) => i.id),
    ['a']
  );
  const summary = summarizeIncomes(INCOMES);
  assert.equal(summary.total, 500.3);
  assert.equal(summary.count, 3);
  assert.deepEqual(summary.byCategory, [
    { category: 'Patrocinio', total: 500 },
    { category: 'Rifa', total: 0.3 },
  ]);
});

test('income vs expense: paid charges + other incomes - paid expenses', () => {
  const totals = incomeVsExpense({
    paymentRequests: [
      { status: 'paid', paidAmount: 100000 },
      { status: 'partial', paidAmount: 0.1 }, // abonos aprobados de un cobro parcial
      { status: 'canceled', paidAmount: 999 }, // cancelado: no cuenta
      { status: 'pending' }, // sin paidAmount
    ],
    incomes: [{ amount: 0.2 }, { amount: 50000 }, { amount: 777, voided: true }],
    expenses: [
      { status: 'pagado', paid_amount: 30000 },
      { status: 'aprobado', paid_amount: 5000 }, // cuota ya pagada
      { status: 'rechazado', paid_amount: 1 },
    ],
  });
  assert.deepEqual(totals, {
    paymentIncome: 100000.1,
    otherIncome: 50000.2,
    totalIncome: 150000.3,
    totalExpensePaid: 35000,
    netBalance: 115000.3,
  });
  assert.deepEqual(incomeVsExpense({}), {
    paymentIncome: 0,
    otherIncome: 0,
    totalIncome: 0,
    totalExpensePaid: 0,
    netBalance: 0,
  });
});

test('today is the club day (Bogotá)', () => {
  assert.equal(clubToday(new Date('2026-12-02T03:00:00Z')), '2026-12-01');
  assert.equal(clubToday(new Date('2026-12-02T06:00:00Z')), '2026-12-02');
});

test('only edit conflicts reload the form', () => {
  const err = (status, message) => ({ status, message });
  assert.equal(isEditConflict(err(409, 'The income was changed by someone else; reload it')), true);
  assert.equal(
    isEditConflict(err(409, 'The income was changed or voided meanwhile; reload it')),
    true
  );
  assert.equal(isEditConflict(err(409, 'The income is voided')), true);
  assert.equal(isEditConflict(err(409, 'Bank account is inactive')), false);
  assert.equal(isEditConflict(err(422, 'date cannot be in the future')), false);
  assert.equal(isEditConflict(undefined), false);
});
