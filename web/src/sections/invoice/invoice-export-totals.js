// Pure money rules of the "Pagos Totales" Excel (no app imports, so `node --test` can run them).

// Same order as the "Pagos Totales" tabs.
const STATUS_ORDER = ['approval_pending', 'pending', 'partial', 'overdue', 'paid'];

// A canceled charge is not owed and not collected: it stays in the list but out of every money total.
export const isCountedInTotals = (statusKey) => statusKey !== 'canceled';

// The API spells it `canceled`; the locale key is `cancelled`.
export const statusLabelKey = (status) => (status === 'canceled' ? 'cancelled' : status);

// Count and money per status (tab order first, then any other status). Canceled rows are counted
// but add no money.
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
    if (isCountedInTotals(r.statusKey)) {
      cur.amount += r.amount;
      cur.paid += r.paid;
      cur.remaining += r.remaining;
    }
    map.set(r.statusKey, cur);
  });
  const rank = (k) => (STATUS_ORDER.includes(k) ? STATUS_ORDER.indexOf(k) : STATUS_ORDER.length);
  return [...map.values()].sort((a, b) => rank(a.statusKey) - rank(b.statusKey));
}

// Grand totals of the money columns over the rows.
export function sumRows(rows) {
  return rows.reduce(
    (acc, r) =>
      isCountedInTotals(r.statusKey)
        ? {
            amount: acc.amount + r.amount,
            paid: acc.paid + r.paid,
            remaining: acc.remaining + r.remaining,
          }
        : acc,
    { amount: 0, paid: 0, remaining: 0 }
  );
}
