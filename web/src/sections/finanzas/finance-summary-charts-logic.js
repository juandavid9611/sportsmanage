// Gráficos del Resumen financiero (fase 2): a dónde lleva cada barra o segmento y cómo se llama. Puro, `node --test`.
// Los datos llegan calculados en `summary.charts` (api/core/finance_summary.py).

/* eslint-disable import/extensions */
import { paymentTypeLabelKey } from '../invoice/invoice-list-params.js';
import { chargesLink, incomesLink, expensesLink } from './finance-summary-params.js';
/* eslint-enable import/extensions */

const pad = (n) => String(n).padStart(2, '0');
const OLDEST_DUE = '2000-01-01'; // "más de 90 días" no tiene inicio: Pagos Totales necesita las dos fechas

// { from, to } de un mes 'YYYY-MM' (para llevar el resumen a ese mes al hacer clic en su barra).
export function monthRange(month) {
  const [y, m] = month.split('-').map(Number);
  const last = new Date(Date.UTC(y, m, 0)).getUTCDate();
  return { from: `${y}-${pad(m)}-01`, to: `${y}-${pad(m)}-${pad(last)}` };
}

export const AGING_LABELS = {
  current: 'label_summary_aging_current',
  d1_30: 'label_summary_aging_1_30',
  d31_60: 'label_summary_aging_31_60',
  d61_90: 'label_summary_aging_61_90',
  d90_plus: 'label_summary_aging_90_plus',
};

export const FUNNEL_LABELS = {
  registered: 'label_summary_funnel_registered',
  approved: 'label_summary_funnel_approved',
  paid: 'label_summary_funnel_paid',
  rejected: 'label_summary_funnel_rejected',
};

// Tramo de cartera -> cobros de ese tramo: al día = pendientes; vencidos por su rango de vencimiento.
export function agingLink(bucket, { categoryId } = {}) {
  if (bucket.key === 'current') return chargesLink({ status: 'pending', categoryId });
  return chargesLink({
    status: 'overdue',
    from: bucket.due_from || OLDEST_DUE,
    to: bucket.due_to,
    categoryId,
  });
}

// Segmento de la composición de ingresos -> cobros pagados de ese tipo, u otros ingresos de esa categoría.
export function incomeSliceLink(item, filters) {
  const { from, to, categoryId, bankAccountId } = filters;
  if (item.source === 'income') {
    return incomesLink({ from, to, categoryId, bankAccountId, tipo: item.key });
  }
  return chargesLink({
    status: 'paid',
    tipo: item.key === 'other' ? null : item.key,
    from,
    to,
    categoryId,
  });
}

export function expenseSliceLink(item, filters) {
  const { from, to, categoryId, bankAccountId } = filters;
  return expensesLink({ tipo: item.key, from, to, categoryId, bankAccountId });
}

const FUNNEL_STATUS = {
  registered: null,
  approved: 'aprobado',
  paid: 'pagado',
  rejected: 'rechazado',
};

export function funnelLink(stage, filters) {
  const { from, to, categoryId, bankAccountId } = filters;
  return expensesLink({ status: FUNNEL_STATUS[stage.key], from, to, categoryId, bankAccountId });
}

// Nombre de un segmento de ingresos: el tipo de cobro traducido (`t`) o la categoría del ingreso tal cual.
export function incomeItemLabel(item, t) {
  if (item.source === 'income') return item.key;
  if (item.key === 'other') return t('label_summary_other_charges');
  const key = paymentTypeLabelKey(item.key);
  return key ? t(key) : item.key;
}
