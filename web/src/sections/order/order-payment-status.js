// Payment state of a shop order, the same one "Pagos Totales" shows for its payment request
// (the API sends it as `paymentStatus`). Labels are i18n keys shared with the invoice list.

export const ORDER_PAYMENT_TABS = [
  { value: 'all', color: 'default' },
  { value: 'approval_pending', color: 'secondary' },
  { value: 'pending', color: 'warning' },
  { value: 'partial', color: 'info' },
  { value: 'overdue', color: 'error' },
  { value: 'paid', color: 'success' },
  { value: 'cancelled', color: 'error' },
  { value: 'refunded', color: 'default' },
];

const COLORS = Object.fromEntries(ORDER_PAYMENT_TABS.map((tab) => [tab.value, tab.color]));

// A cancelled or refunded order is shown as such whatever its charge says. The API spells the charge
// state `canceled` (one l) while the order and the locale use `cancelled`.
// Orders without a payment request (old ones) fall back to the order status.
export function getOrderPaymentStatus(order) {
  if (order?.status === 'cancelled' || order?.status === 'refunded') return order.status;
  if (order?.paymentStatus) {
    return order.paymentStatus === 'canceled' ? 'cancelled' : order.paymentStatus;
  }
  if (order?.status === 'paid' || order?.status === 'completed') return 'paid';
  return 'pending';
}

export const paymentStatusColor = (status) => COLORS[status] || 'default';
