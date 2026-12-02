import test from 'node:test';
import assert from 'node:assert/strict';

/* eslint-disable import/extensions */
import {
  agingLink,
  monthLink,
  funnelLink,
  monthRange,
  incomeItemLabel,
  incomeSliceLink,
  expenseSliceLink,
} from './finance-summary-charts-logic.js';
/* eslint-enable import/extensions */

const F = { from: '2026-12-01', to: '2026-12-31', categoryId: 'all', bankAccountId: 'all' };

test('month bars open that month', () => {
  assert.deepEqual(monthRange('2026-02'), { from: '2026-02-01', to: '2026-02-28' });
  assert.deepEqual(monthRange('2024-02'), { from: '2024-02-01', to: '2024-02-29' });
});

test('aging buckets open those charges', () => {
  assert.equal(
    agingLink({ key: 'current' }, F),
    '/dashboard/invoice?status=pending&categoria=todas'
  );
  assert.equal(
    agingLink(
      { key: 'd31_60', due_from: '2026-10-16', due_to: '2026-11-14' },
      { categoryId: 'ws1' }
    ),
    '/dashboard/invoice?status=overdue&start=2026-10-16&end=2026-11-14&fecha=vencimiento&categoria=ws1'
  );
  assert.equal(
    agingLink({ key: 'd90_plus', due_from: null, due_to: '2026-09-15' }, F),
    '/dashboard/invoice?status=overdue&start=2000-01-01&end=2026-09-15&fecha=vencimiento&categoria=todas'
  );
});

test('composition slices and funnel stages open their lists', () => {
  assert.equal(
    incomeSliceLink({ source: 'charge', key: 'monthly' }, F),
    '/dashboard/finanzas/movimientos?tipo=cobros&clase=monthly&desde=2026-12-01&hasta=2026-12-31'
  );
  assert.equal(
    incomeSliceLink({ source: 'income', key: 'Patrocinio' }, F),
    '/dashboard/finanzas/ingresos?tipo=Patrocinio&desde=2026-12-01&hasta=2026-12-31'
  );
  assert.equal(
    expenseSliceLink({ key: 'Cancha' }, { ...F, bankAccountId: 'bac_1' }),
    '/dashboard/finanzas/movimientos?tipo=egresos&clase=Cancha&desde=2026-12-01&hasta=2026-12-31&cuenta=bac_1'
  );
  assert.equal(
    monthLink('2026-02', { categoryId: 'ws1', bankAccountId: 'all' }),
    '/dashboard/finanzas/movimientos?desde=2026-02-01&hasta=2026-02-28&categoria=ws1'
  );
  assert.equal(
    funnelLink({ key: 'paid' }, F),
    '/dashboard/finanzas?estado=pagado&desde=2026-12-01&hasta=2026-12-31'
  );
  assert.equal(
    funnelLink({ key: 'registered' }, F),
    '/dashboard/finanzas?desde=2026-12-01&hasta=2026-12-31'
  );
});

test('income slice labels', () => {
  const t = (key) => `T(${key})`;
  assert.equal(
    incomeItemLabel({ source: 'charge', key: 'monthly' }, t),
    'T(label_payment_type_monthly)'
  );
  assert.equal(incomeItemLabel({ source: 'charge', key: 'Cuota rara' }, t), 'Cuota rara');
  assert.equal(
    incomeItemLabel({ source: 'charge', key: 'other' }, t),
    'T(label_summary_other_charges)'
  );
  assert.equal(incomeItemLabel({ source: 'income', key: 'Rifa' }, t), 'Rifa');
});
