// Payment state of a shop order, the same one "Pagos Totales" shows for its payment request
// (the API sends it as `paymentStatus`). Labels are i18n keys shared with the invoice list.

export const ORDER_PAYMENT_TABS = [
  { value: 'all', color: 'default' },
  { value: 'approval_pending', color: 'secondary' },
  { value: 'pending', color: 'warning' },
  { value: 'partial', color: 'info' },
  { value: 'overdue', color: 'error' },
  { value: 'paid', color: 'success' },
];

const COLORS = Object.fromEntries(ORDER_PAYMENT_TABS.map((tab) => [tab.value, tab.color]));

// Orders without a payment request (old ones) fall back to the order status.
export function getOrderPaymentStatus(order) {
  if (order?.paymentStatus) return order.paymentStatus;
  if (order?.status === 'paid' || order?.status === 'completed') return 'paid';
  if (order?.status === 'cancelled' || order?.status === 'refunded') return order.status;
  return 'pending';
}

export const paymentStatusColor = (status) => COLORS[status] || 'default';
