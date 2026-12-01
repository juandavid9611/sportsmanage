import test from 'node:test';
import assert from 'node:assert/strict';

/* eslint-disable import/extensions */
import {
  kpiLink,
  KPI_CARDS,
  formatKpi,
  changeTone,
  formatMoney,
  formatChange,
} from './finance-summary-kpis.js';
/* eslint-enable import/extensions */

test('the eight KPI cards', () => {
  assert.deepEqual(
    KPI_CARDS.map((card) => card.key),
    [
      'total_income',
      'expenses_paid',
      'net_balance',
      'cash_balance',
      'collection_rate',
      'receivables',
      'cash_months',
      'operating_margin',
    ]
  );
});

test('variation colour follows the good direction', () => {
  assert.equal(changeTone(12.5, true), 'success');
  assert.equal(changeTone(12.5, false), 'error'); // more expenses is bad
  assert.equal(changeTone(-3, false), 'success');
  assert.equal(changeTone(0, true), 'default');
  assert.equal(changeTone(null, true), 'default');
});

test('COP without decimals and with "." for thousands', () => {
  assert.equal(formatMoney(1660000), '$ 1.660.000');
  assert.equal(formatMoney(-2500.6), '-$ 2.501');
  assert.equal(formatMoney(0), '$ 0');
  assert.equal(formatKpi(46.66, 'pct'), '46,7 %');
  assert.equal(formatKpi(2.5, 'months'), '2,5');
  assert.equal(formatKpi(null, 'money'), '—');
  assert.equal(formatChange(12.5, 'pct'), '+12,5 %');
  assert.equal(formatChange(-3.3, 'pts'), '-3,3 pts');
  assert.equal(formatChange(null, 'pct'), null);
});

test('each card opens its detail with the filters', () => {
  const f = { from: '2026-12-01', to: '2026-12-31', categoryId: 'all', bankAccountId: 'all' };
  assert.equal(
    kpiLink('total_income', f),
    '/dashboard/finanzas/movimientos?tipo=cobros%2Cingresos&desde=2026-12-01&hasta=2026-12-31'
  );
  assert.equal(
    kpiLink('collection_rate', f),
    '/dashboard/invoice?start=2026-12-01&end=2026-12-31&fecha=vencimiento&categoria=todas'
  );
  assert.equal(
    kpiLink('expenses_paid', f),
    '/dashboard/finanzas/movimientos?tipo=egresos&desde=2026-12-01&hasta=2026-12-31'
  );
  assert.equal(
    kpiLink('net_balance', f),
    '/dashboard/finanzas/movimientos?desde=2026-12-01&hasta=2026-12-31'
  );
  assert.equal(
    kpiLink('cash_balance', { ...f, bankAccountId: 'bac_1' }),
    '/dashboard/finanzas/accounts?cuenta=bac_1'
  );
  assert.equal(kpiLink('receivables', f), '/dashboard/invoice?status=overdue&categoria=todas');
  assert.equal(kpiLink('nope', f), null);
});
