import { fDate } from 'src/utils/format-time';
import { downloadExcel } from 'src/utils/excel-download';
import { getPaidAmount, getRemainingAmount } from 'src/utils/payment-request';

import { paymentTypeLabelKey } from './invoice-list-params';

// Same order as the "Pagos Totales" tabs.
const STATUS_ORDER = ['approval_pending', 'pending', 'partial', 'overdue', 'paid'];

const num = (v) => {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
};

// One row per payment request, with what was paid and what is left.
export function buildInvoiceRows(invoices, t) {
  return (invoices || []).map((inv) => {
    const type = (inv.category || '').trim();
    const typeKey = paymentTypeLabelKey(type);
    return {
      payer: inv.paymentRequestTo?.name || t('unnamed_user'),
      email: inv.paymentRequestTo?.email || '',
      group: inv.group || '',
      type: typeKey ? t(typeKey) : type,
      concept: inv.concept || '',
      description: inv.description || '',
      created: inv.createDate ? fDate(inv.createDate) : '',
      due: inv.dueDate ? fDate(inv.dueDate) : '',
      amount: num(inv.totalAmount),
      paid: num(getPaidAmount(inv)),
      remaining: num(getRemainingAmount(inv)),
      statusKey: inv.status || '',
      status: inv.status ? t(inv.status) : '',
    };
  });
}

// Count and money per status (tab order first, then any other status).
export function buildStatusSummary(rows) {
  const map = new Map();
  rows.forEach((r) => {
    const cur = map.get(r.statusKey) || {
      statusKey: r.statusKey,
      status: r.status,
      count: 0,
      amount: 0,
      paid: 0,
      remaining: 0,
    };
    cur.count += 1;
    cur.amount += r.amount;
    cur.paid += r.paid;
    cur.remaining += r.remaining;
    map.set(r.statusKey, cur);
  });
  const rank = (k) => (STATUS_ORDER.includes(k) ? STATUS_ORDER.indexOf(k) : STATUS_ORDER.length);
  return [...map.values()].sort((a, b) => rank(a.statusKey) - rank(b.statusKey));
}

export async function downloadInvoicesExcel({ invoices, t, fileName }) {
  const rows = buildInvoiceRows(invoices, t);
  const summary = buildStatusSummary(rows);
  const sum = (key) => summary.reduce((acc, r) => acc + r[key], 0);

  await downloadExcel({
    fileName,
    sheets: [
      {
        name: t('label_invoice_export_sheet_requests'),
        columns: [
          { header: t('label_export_player'), key: 'payer', width: 30 },
          { header: t('label_export_email'), key: 'email', width: 28 },
          { header: t('category'), key: 'group', width: 16 },
          { header: t('label_invoice_export_type'), key: 'type', width: 18 },
          { header: t('concept'), key: 'concept', width: 30 },
          { header: t('label_invoice_export_description'), key: 'description', width: 36 },
          { header: t('label_invoice_export_created'), key: 'created', width: 14 },
          { header: t('due'), key: 'due', width: 14 },
          { header: t('amount'), key: 'amount', width: 14, money: true },
          { header: t('label_invoice_export_paid'), key: 'paid', width: 14, money: true },
          { header: t('label_invoice_export_remaining'), key: 'remaining', width: 14, money: true },
          { header: t('status'), key: 'status', width: 14 },
        ],
        rows,
        totalRow: {
          payer: t('total'),
          amount: sum('amount'),
          paid: sum('paid'),
          remaining: sum('remaining'),
        },
      },
      {
        name: t('label_invoice_export_sheet_summary'),
        columns: [
          { header: t('status'), key: 'status', width: 16 },
          { header: t('label_invoice_export_count'), key: 'count', width: 10 },
          { header: t('amount'), key: 'amount', width: 16, money: true },
          { header: t('label_invoice_export_paid'), key: 'paid', width: 16, money: true },
          { header: t('label_invoice_export_remaining'), key: 'remaining', width: 16, money: true },
        ],
        rows: summary,
        totalRow: {
          status: t('total'),
          count: rows.length,
          amount: sum('amount'),
          paid: sum('paid'),
          remaining: sum('remaining'),
        },
      },
    ],
  });

  return rows.length;
}
