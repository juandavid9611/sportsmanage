// Presupuesto de INGRESOS del club (sin React ni i18n, para probarlo con `node --test`).
//
// Cuando se crean las mensualidades (cobros / payment_requests), su total es lo PRESUPUESTADO que
// entraría ese mes; a medida que pasan a pagado (abonos aprobados, `paidAmount`) se va llenando.
// Es el espejo de `computeBudgetStatus` (egresos) en budget-logic.js, y `computeMonthBalance` pone
// los dos lados juntos.

/* eslint-disable import/extensions */
import { getPaidAmount } from '../../utils/payment-request.js';
import { toMonthKey, progressPercent } from './budget-logic.js';
/* eslint-enable import/extensions */

// Estados reales de un cobro (api/schemas/payments.py): paid, partial, pending, overdue,
// approval_pending y canceled. Solo 'canceled' deja de contar; 'rejected' no existe como estado del
// cobro (es de un abono, que vuelve el cobro a pending/overdue), pero se excluye por si llega.
const EXCLUDED_STATUSES = new Set(['canceled', 'rejected']);

// Grupo de los cobros sin `category`.
export const NO_CATEGORY = 'other';

// Mes ('YYYY-MM') en que cuenta un cobro: el de su fecha de vencimiento; si no tiene (o no es una
// fecha usable), el de su fecha de creación. null si no hay ninguna.
export function paymentRequestMonth(request) {
  return toMonthKey(request?.dueDate) || toMonthKey(request?.createDate);
}

export function countsAsIncome(request) {
  return !EXCLUDED_STATUSES.has(request?.status);
}

function isFullyPaid(request, total, paid) {
  return request.status === 'paid' || (total > 0 && paid >= total);
}

function emptyGroup(category) {
  return { category, count: 0, paidCount: 0, budgeted: 0, collected: 0 };
}

function finish(group) {
  return {
    ...group,
    pending: Math.max(group.budgeted - group.collected, 0),
    progress: progressPercent(group.collected, group.budgeted),
  };
}

// Cobros del mes agrupados por concepto (`category` del cobro). `paymentRequests` = los cobros del
// club ya filtrados por categoría de workspace si hace falta; aquí solo se filtra el mes y el estado.
// Devuelve los totales y `groups` (uno por concepto, de mayor a menor presupuestado).
export function summarizeIncome(paymentRequests, month) {
  const total = emptyGroup(null);
  const byCategory = new Map();

  (paymentRequests || []).forEach((request) => {
    if (!countsAsIncome(request) || paymentRequestMonth(request) !== month) return;
    const amount = Number(request.totalAmount) || 0;
    const paid = getPaidAmount(request) || 0;
    const key = (request.category || '').trim() || NO_CATEGORY;
    if (!byCategory.has(key)) byCategory.set(key, emptyGroup(key));
    const fullyPaid = isFullyPaid(request, amount, paid) ? 1 : 0;
    [total, byCategory.get(key)].forEach((group) => {
      group.count += 1;
      group.paidCount += fullyPaid;
      group.budgeted += amount;
      group.collected += paid;
    });
  });

  const { category, ...totals } = finish(total);
  return {
    ...totals,
    groups: [...byCategory.values()]
      .map(finish)
      .sort((a, b) => b.budgeted - a.budgeted || a.category.localeCompare(b.category)),
  };
}

// Balance del mes. `income` = resultado de summarizeIncome; `expenses` = `computeBudgetStatus().totals`.
//  - expected: ingresos presupuestados - egresos presupuestados (lo que debería sobrar).
//  - actual: recaudado - gastado a la fecha (todo lo que salió en el mes, dentro y fuera del
//    presupuesto: `spentAll`).
// Positivo = superávit, negativo = déficit.
export function computeMonthBalance(income, expenses) {
  const expected = (income?.budgeted || 0) - (expenses?.budgeted || 0);
  const actual = (income?.collected || 0) - (expenses?.spentAll || 0);
  return { expected, actual, expectedNegative: expected < 0, actualNegative: actual < 0 };
}
