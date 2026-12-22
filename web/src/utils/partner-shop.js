// Tienda de aliados: reglas puras de la UI (estados de pedido, formulario de producto, precios, contacto).
// Los estados y transiciones reflejan api/core/partner_shop.py.

export const ORDER_STATUSES = [
  { value: 'received', label: 'Recibido', color: 'info', icon: 'solar:inbox-in-bold-duotone' },
  { value: 'preparing', label: 'En preparación', color: 'warning', icon: 'solar:box-bold-duotone' },
  {
    value: 'ready',
    label: 'Listo para entregar',
    color: 'primary',
    icon: 'solar:bag-check-bold-duotone',
  },
  {
    value: 'delivered',
    label: 'Entregado',
    color: 'success',
    icon: 'solar:check-circle-bold-duotone',
  },
  {
    value: 'cancelled',
    label: 'Cancelado',
    color: 'error',
    icon: 'solar:close-circle-bold-duotone',
  },
];

const TRANSITIONS = {
  received: ['preparing', 'ready', 'delivered', 'cancelled'],
  preparing: ['ready', 'delivered', 'cancelled'],
  ready: ['delivered', 'cancelled'],
  delivered: [],
  cancelled: [],
};

export const OPEN_STATUSES = ['received', 'preparing', 'ready'];

export const PRODUCT_CATEGORIES = [
  'Ropa y calzado',
  'Accesorios',
  'Suplementos y nutrición',
  'Comida y bebida',
  'Servicios',
  'Otros',
];

export function orderStatus(value) {
  return (
    ORDER_STATUSES.find((s) => s.value === value) || {
      value,
      label: value,
      color: 'default',
      icon: 'solar:question-circle-bold-duotone',
    }
  );
}

// Los estados a los que el aliado puede mover el pedido (cancelar va aparte, con confirmación).
export function nextStatuses(current) {
  return (TRANSITIONS[current] || []).map(orderStatus);
}

export function isOpenOrder(order) {
  return OPEN_STATUSES.includes(order?.status);
}

// Conteo por pestaña: { all, received, preparing, ... }.
export function countByStatus(orders) {
  const counts = { all: orders.length };
  ORDER_STATUSES.forEach((s) => {
    counts[s.value] = orders.filter((o) => o.status === s.value).length;
  });
  return counts;
}

// Precio que paga el jugador y el % de descuento del convenio (0 si no hay).
export function agreementPrice(product) {
  const price = Number(product?.price) || 0;
  const sale = product?.priceSale == null ? null : Number(product.priceSale);
  const final = sale != null && sale > 0 && sale < price ? sale : price;
  const discount = price > 0 && final < price ? Math.round(((price - final) / price) * 100) : 0;
  return { price, final, discount };
}

export function isUnlimited(product) {
  return product?.inventoryType === 'unlimited';
}

export function isPaused(product) {
  return product?.publish === 'draft';
}

// Cuántas unidades puede pedir el jugador de un producto (máximo 50 por línea, como el API).
export function maxOrderQty(product) {
  if (isUnlimited(product)) return 50;
  return Math.max(0, Math.min(50, Number(product?.available) || 0));
}

export function stockLabel(product) {
  if (isUnlimited(product)) return 'Sin control de stock';
  const n = Number(product?.available) || 0;
  if (n === 0) return 'Agotado';
  return n === 1 ? '1 disponible' : `${n} disponibles`;
}

// Formulario del aliado <-> API.
export function productFormValues(product) {
  return {
    name: product?.name || '',
    description: product?.description || '',
    category: product?.category || PRODUCT_CATEGORIES[0],
    price: product?.price ?? '',
    priceSale: product?.priceSale ?? '',
    trackStock: product ? !isUnlimited(product) : true,
    stock: product && !isUnlimited(product) ? product.available ?? 0 : 0,
    paused: product ? isPaused(product) : false,
    images: product?.images || [],
  };
}

// `initial`: los valores con que se abrió el formulario al editar. El stock solo viaja si cambió, con `stockBase`
// (lo que había al abrir): si entraron pedidos mientras tanto, el API responde 409 en vez de pisarlos.
export function productPayload(values, initial) {
  const sale =
    values.priceSale === '' || values.priceSale == null ? null : Number(values.priceSale);
  const payload = {
    name: values.name.trim(),
    description: values.description?.trim() || null,
    category: values.category,
    price: Number(values.price),
    priceSale: sale && sale > 0 ? sale : null,
    paused: !!values.paused,
  };
  const stock = values.trackStock ? Number(values.stock) || 0 : null;
  if (!initial) return { ...payload, stock };
  const before = initial.trackStock ? Number(initial.stock) || 0 : null;
  if (stock !== before) {
    payload.stock = stock;
    if (initial.trackStock) payload.stockBase = before;
  }
  return payload;
}

// Enlace de WhatsApp al comprador (Colombia: un número de 10 dígitos recibe el 57).
export function whatsappHref(phone, text = '') {
  const digits = String(phone || '').replace(/\D/g, '');
  if (digits.length < 10) return null;
  const full = digits.length === 10 ? `57${digits}` : digits;
  const query = text ? `?text=${encodeURIComponent(text)}` : '';
  return `https://wa.me/${full}${query}`;
}

export function orderWhatsappText(order) {
  const status = orderStatus(order.status).label.toLowerCase();
  return `Hola ${order.buyer?.name || ''}, te escribimos de ${order.partnerName} por tu pedido ${order.number} (${status}).`;
}

export function contactConsentText(partnerName) {
  return `Autorizo al club a compartir mi nombre, mi equipo, mi correo y mi teléfono con ${partnerName} únicamente para gestionar este pedido.`;
}

export function itemsSummary(order) {
  return (order?.items || []).map((i) => `${i.quantity} × ${i.name}`).join(', ');
}
