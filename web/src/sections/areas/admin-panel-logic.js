// Panel administrativo v1 (D15): counts over lists the admin screens already load (GET /orders,
// GET /products, GET /users?workspace_id=). Pure, `node --test`.

const list = (value) => (Array.isArray(value) ? value : []);

// Order statuses: services/order_rules.ORDER_STATUSES (pending, processing, paid, completed, cancelled,
// refunded). The tile shows the three that still need the admin; the rest only count in `total`.
export function countOrdersByStatus(orders) {
  const rows = list(orders);
  const count = (status) => rows.filter((order) => order?.status === status).length;
  return {
    pending: count('pending'),
    processing: count('processing'),
    paid: count('paid'),
    total: rows.length,
  };
}

// Active = published; the product form treats anything but 'draft' as published.
export function countActiveProducts(products) {
  const rows = list(products);
  return { active: rows.filter((product) => product?.publish !== 'draft').length, total: rows.length };
}

// Active = not disabled (pending confirmation still counts as a member).
export function countActiveUsers(users) {
  const rows = list(users);
  return { active: rows.filter((user) => user?.status !== 'disabled').length, total: rows.length };
}
