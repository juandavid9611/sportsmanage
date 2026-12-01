import test from 'node:test';
import assert from 'node:assert/strict';

/* eslint-disable import/extensions */
import {
  incomeToForm,
  incomeMonths,
  filterIncomes,
  incomePayload,
  emptyIncomeForm,
  incomeFormError,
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
  workspaceId: '',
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
  assert.equal(INCOME_CATEGORIES.includes('Otros'), true);
});

test('payload and form round trip', () => {
  assert.deepEqual(incomePayload(VALID), {
    date: '2026-11-20',
    amount: 500000,
    bank_account_id: 'bac_1',
    category: 'Patrocinio',
    detail: 'Patrocinio tienda',
    workspace_id: null,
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
