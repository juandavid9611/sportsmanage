// Regla de pagos en cuotas de un payment_request (ver issue #190) — un
// solo lugar para "cuánto ya se cobró" y "cuánto falta cobrar", para que
// Presupuesto y Cuentas por Cobrar no la repitan cada uno por su lado y
// terminen desincronizadas si cambia. El estado (status) lo calcula el
// servidor; acá solo se lee, nunca se deriva.

// Lo ya aprobado y cobrado: paidAmount lo lleva el backend, salvo en los
// cobros viejos ya 'paid' (de antes de las cuotas), que no lo traen.
export function getPaidAmount(paymentRequest) {
  if (paymentRequest.status === 'paid') return paymentRequest.totalAmount;
  return paymentRequest.paidAmount || 0;
}

export function getRemainingAmount(paymentRequest) {
  return Math.max(paymentRequest.totalAmount - getPaidAmount(paymentRequest), 0);
}
