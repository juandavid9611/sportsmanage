// Tarjetas de KPI del Resumen financiero (puro, `node --test`): orden, formato, color de la variación y a dónde lleva
// cada una. Los valores llegan calculados de GET /finance/summary (api/core/finance_summary.py).

// eslint-disable-next-line import/extensions
import { chargesLink, accountLink, movementsLink } from './finance-summary-params.js';

// format: money (COP sin decimales) | pct (%, 1 decimal) | months (meses, 1 decimal)
export const KPI_CARDS = [
  {
    key: 'total_income',
    label: 'label_kpi_total_income',
    format: 'money',
    icon: 'solar:wallet-money-bold-duotone',
  },
  {
    key: 'expenses_paid',
    label: 'label_kpi_expenses_paid',
    format: 'money',
    icon: 'solar:bill-list-bold-duotone',
  },
  {
    key: 'net_balance',
    label: 'label_kpi_net_balance',
    format: 'money',
    icon: 'solar:scale-bold-duotone',
  },
  {
    key: 'cash_balance',
    label: 'label_kpi_cash_balance',
    format: 'money',
    icon: 'solar:safe-square-bold-duotone',
  },
  {
    key: 'collection_rate',
    label: 'label_kpi_collection_rate',
    format: 'pct',
    icon: 'solar:chart-2-bold-duotone',
  },
  {
    key: 'receivables',
    label: 'label_kpi_receivables',
    format: 'money',
    icon: 'solar:hourglass-bold-duotone',
  },
  {
    key: 'cash_months',
    label: 'label_kpi_cash_months',
    format: 'months',
    icon: 'solar:calendar-bold-duotone',
  },
  {
    key: 'operating_margin',
    label: 'label_kpi_operating_margin',
    format: 'pct',
    icon: 'solar:graph-up-bold-duotone',
  },
];

// Color de la variación: verde si va en la dirección buena, rojo si no, gris sin variación.
export function changeTone(change, upIsGood) {
  if (change === null || change === undefined || change === 0) return 'default';
  return change > 0 === upIsGood ? 'success' : 'error';
}

const number = (value, digits) =>
  Number(value).toLocaleString('es-CO', {
    minimumFractionDigits: 0,
    maximumFractionDigits: digits,
  });

// COP con "." de miles y sin decimales.
export function formatMoney(value) {
  const rounded = Math.round(Number(value) || 0);
  return `$ ${number(Math.abs(rounded), 0)}`.replace('$ ', rounded < 0 ? '-$ ' : '$ ');
}

// Texto del valor (null = sin dato: "—").
export function formatKpi(value, format) {
  if (value === null || value === undefined) return '—';
  if (format === 'pct') return `${number(value, 1)} %`;
  if (format === 'months') return number(value, 1);
  return formatMoney(value);
}

// "+12,5 %" o "-3,3 pts" (null = sin base para comparar).
export function formatChange(change, unit) {
  if (change === null || change === undefined) return null;
  const sign = change > 0 ? '+' : '';
  return `${sign}${number(change, 1)} ${unit === 'pts' ? 'pts' : '%'}`;
}

// A dónde lleva cada tarjeta (con el periodo, la categoría y la cuenta del resumen).
export function kpiLink(key, filters) {
  const { from, to, categoryId, bankAccountId } = filters;
  const movements = (kinds) => movementsLink({ kinds, from, to, categoryId, bankAccountId });
  switch (key) {
    // Ingresos y egresos cuentan por el día en que la plata se movió: la lista de movimientos suma lo mismo.
    case 'total_income':
      return movements(['charge', 'income']);
    case 'expenses_paid':
      return movements(['expense']);
    case 'net_balance':
    case 'operating_margin':
      return movements([]);
    // La tasa de recaudo es sobre lo facturado (vencimiento): Pagos Totales por vencimiento.
    case 'collection_rate':
      return chargesLink({ from, to, categoryId });
    case 'cash_balance':
    case 'cash_months':
      return accountLink(bankAccountId);
    case 'receivables':
      return chargesLink({ status: 'overdue', categoryId });
    default:
      return null;
  }
}
