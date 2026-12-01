import test from 'node:test';
import assert from 'node:assert/strict';

/* eslint-disable import/extensions */
import {
  isIsoDate,
  clubToday,
  chargesLink,
  accountLink,
  presetRange,
  incomesLink,
  summaryQuery,
  expensesLink,
  movementsLink,
  movementsQuery,
  chargeRangeDate,
  parseSummaryParams,
  parseMovementsParams,
  parseIncomeListParams,
  serializeSummaryParams,
  parseChargeScopeParams,
  parseExpenseListParams,
} from './finance-summary-params.js';
/* eslint-enable import/extensions */

const TODAY = '2026-02-15';
const qs = (text) => new URLSearchParams(text);

test('preset ranges', () => {
  assert.deepEqual(presetRange('mes', TODAY), { from: '2026-02-01', to: '2026-02-28' });
  assert.deepEqual(presetRange('mes_anterior', TODAY), { from: '2026-01-01', to: '2026-01-31' });
  assert.deepEqual(presetRange('mes_anterior', '2026-01-10'), {
    from: '2025-12-01',
    to: '2025-12-31',
  });
  assert.deepEqual(presetRange('trimestre', TODAY), { from: '2026-01-01', to: '2026-03-31' });
  assert.deepEqual(presetRange('trimestre', '2026-11-30'), {
    from: '2026-10-01',
    to: '2026-12-31',
  });
  assert.deepEqual(presetRange('anio', TODAY), { from: '2026-01-01', to: '2026-12-31' });
  assert.equal(isIsoDate('2026-02-30'), false);
});

test('summary params round trip and invalid values', () => {
  assert.deepEqual(parseSummaryParams(qs(''), TODAY), {
    preset: 'mes',
    from: '2026-02-01',
    to: '2026-02-28',
    categoryId: 'all',
    bankAccountId: 'all',
  });
  const custom = parseSummaryParams(
    qs('periodo=personalizado&desde=2026-01-10&hasta=2026-02-05&categoria=ws1&cuenta=bac_1'),
    TODAY
  );
  assert.deepEqual(custom, {
    preset: 'personalizado',
    from: '2026-01-10',
    to: '2026-02-05',
    categoryId: 'ws1',
    bankAccountId: 'bac_1',
  });
  assert.deepEqual(serializeSummaryParams(custom), {
    periodo: 'personalizado',
    desde: '2026-01-10',
    hasta: '2026-02-05',
    categoria: 'ws1',
    cuenta: 'bac_1',
  });
  // a bad custom range falls back to this month; junk ids are ignored
  const bad = parseSummaryParams(
    qs('periodo=personalizado&desde=2026-03-01&hasta=2026-01-01&categoria=<x>'),
    TODAY
  );
  assert.equal(bad.preset, 'mes');
  assert.equal(bad.categoryId, 'all');
  assert.deepEqual(serializeSummaryParams(parseSummaryParams(qs('periodo=anio'), TODAY)), {
    periodo: 'anio',
  });
  assert.deepEqual(summaryQuery(custom), {
    date_from: '2026-01-10',
    date_to: '2026-02-05',
    workspace_id: 'ws1',
    bank_account_id: 'bac_1',
  });
});

test('detail links carry the filters', () => {
  const f = { from: '2026-02-01', to: '2026-02-28', categoryId: 'all', bankAccountId: 'bac_1' };
  assert.equal(
    chargesLink({ ...f, status: 'paid' }),
    '/dashboard/invoice?status=paid&start=2026-02-01&end=2026-02-28&fecha=vencimiento&categoria=todas'
  );
  assert.equal(
    chargesLink({ status: 'overdue', categoryId: 'ws1' }),
    '/dashboard/invoice?status=overdue&categoria=ws1'
  );
  assert.equal(
    incomesLink(f),
    '/dashboard/finanzas/ingresos?desde=2026-02-01&hasta=2026-02-28&cuenta=bac_1'
  );
  assert.equal(
    expensesLink({ ...f, status: 'pagado', categoryId: 'ws2' }),
    '/dashboard/finanzas?estado=pagado&desde=2026-02-01&hasta=2026-02-28&categoria=ws2&cuenta=bac_1'
  );
  assert.equal(accountLink('bac_1'), '/dashboard/finanzas/accounts?cuenta=bac_1');
  assert.equal(accountLink('all'), '/dashboard/finanzas/accounts');
});

test('destination views read their params', () => {
  assert.deepEqual(
    parseExpenseListParams(
      qs('estado=pagado&desde=2026-02-01&hasta=2026-02-28&categoria=ws1&cuenta=bac_1')
    ),
    {
      status: 'pagado',
      expenseType: 'all',
      from: '2026-02-01',
      to: '2026-02-28',
      categoryId: 'ws1',
      accountId: 'bac_1',
    }
  );
  assert.deepEqual(parseExpenseListParams(qs('estado=x&desde=2026-02-01&tipo=Cancha')), {
    status: 'all',
    expenseType: 'Cancha',
    from: null,
    to: null,
    categoryId: 'all',
    accountId: 'all',
  });
  assert.deepEqual(
    parseIncomeListParams(qs('desde=2026-02-01&hasta=2026-02-28&tipo=Rifa&cuenta=bac_1'), ['Rifa']),
    {
      from: '2026-02-01',
      to: '2026-02-28',
      category: 'Rifa',
      workspaceId: 'all',
      bankAccountId: 'bac_1',
    }
  );
  assert.deepEqual(parseChargeScopeParams(qs('categoria=todas&fecha=vencimiento')), {
    scope: 'all',
    byDueDate: true,
  });
  assert.deepEqual(parseChargeScopeParams(qs('categoria=ws1')), { scope: 'ws1', byDueDate: false });
  assert.deepEqual(parseChargeScopeParams(qs('')), { scope: null, byDueDate: false });
  assert.equal(chargeRangeDate({ dueDate: 'D', createDate: 'C' }, true), 'D');
  assert.equal(chargeRangeDate({ createDate: 'C' }, true), 'C');
  assert.equal(chargeRangeDate({ dueDate: 'D', createDate: 'C' }, false), 'C');
});

test('today is the club day (Bogotá), not the browser one', () => {
  assert.equal(clubToday(new Date('2026-12-02T03:00:00Z')), '2026-12-01'); // 10 pm in Bogotá
  assert.equal(clubToday(new Date('2026-12-02T06:00:00Z')), '2026-12-02');
});

test('movements: link, params and query', () => {
  const link = movementsLink({
    kinds: ['charge', 'income'],
    type: 'monthly',
    from: '2026-02-01',
    to: '2026-02-28',
    categoryId: 'ws1',
    bankAccountId: 'all',
  });
  assert.equal(
    link,
    '/dashboard/finanzas/movimientos?tipo=cobros%2Cingresos&clase=monthly&desde=2026-02-01&hasta=2026-02-28&categoria=ws1'
  );
  const state = parseMovementsParams(new URL(`http://x${link}`).searchParams, TODAY);
  assert.deepEqual(state, {
    from: '2026-02-01',
    to: '2026-02-28',
    kinds: ['charge', 'income'],
    type: 'monthly',
    categoryId: 'ws1',
    bankAccountId: 'all',
  });
  assert.deepEqual(movementsQuery(state), {
    date_from: '2026-02-01',
    date_to: '2026-02-28',
    kind: 'charge,income',
    type: 'monthly',
    workspace_id: 'ws1',
  });
  // defaults: this month, every kind; junk kinds are ignored
  assert.deepEqual(parseMovementsParams(qs('tipo=nada'), TODAY), {
    from: '2026-02-01',
    to: '2026-02-28',
    kinds: [],
    type: null,
    categoryId: 'all',
    bankAccountId: 'all',
  });
});
