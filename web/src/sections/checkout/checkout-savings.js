// Descuentos del carrito (solo para mostrar). Cada línea guarda `price` (precio con descuento, el que cobra la
// API) y, si el producto o combo tiene precio de oferta, `originalPrice` (precio normal). La API recalcula los
// totales desde el precio de oferta, así que aquí no cambia lo que se cobra: solo se muestra cuánto se ahorra.
// Se calcula en centavos para no arrastrar errores de float.

const cents = (value) => Math.round((Number(value) || 0) * 100);

// Ahorro de una línea: (precio normal - precio con descuento) x cantidad; 0 si no tiene oferta.
export function lineSavings(item) {
  const original = cents(item?.originalPrice);
  const price = cents(item?.price);
  if (!original || original <= price) return 0;
  return ((original - price) * (Number(item?.quantity) || 0)) / 100;
}

export function cartSavings(items) {
  return (items || []).reduce((sum, item) => sum + cents(lineSavings(item)), 0) / 100;
}

// Resumen del pedido: subtotal a precio normal, descuento (ofertas + descuento del pedido) y total. El total es
// el mismo que cobra la API: subtotal con descuento - descuento del pedido + envío.
export function summaryWithSavings({ items, subtotal, discount = 0, shipping = 0 }) {
  const savings = cartSavings(items);
  const fullSubtotal = (cents(subtotal) + cents(savings)) / 100;
  const totalDiscount = (cents(discount) + cents(savings)) / 100;
  const total = (cents(fullSubtotal) - cents(totalDiscount) + cents(shipping)) / 100;
  return { subtotal: fullSubtotal, discount: totalDiscount, total, savings };
}
