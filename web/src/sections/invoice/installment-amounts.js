// Reglas puras de los abonos (cuotas). Sin React ni i18n para poder probarlas con `node --test`.
//
// El jugador NO elige montos: solo sube el comprobante y el abono queda con `amount: null`
// ("monto por definir"). El admin escribe el monto real al revisar. Los abonos viejos pueden
// traer `amount` (lo que el jugador escribió en su momento): se muestra precargado.

// Suma de lo que el admin ya sabe que está en revisión. Los abonos sin monto (null) cuentan 0.
export function sumPendingAmounts(submissions) {
  return (submissions || []).reduce((sum, s) => sum + (Number(s?.amount) || 0), 0);
}

// ¿El abono que se está revisando es la última cuota permitida? Cuentan los abonos aprobados y
// los que esperan revisión (incluido el que se revisa); uno rechazado libera su cuota.
export function isLastInstallment({ installmentsEnabled, maxInstallments, submissions }) {
  if (!installmentsEnabled || !maxInstallments) return false;
  const used = (submissions || []).filter((s) => s.status !== 'rejected').length;
  return used >= maxInstallments;
}

// Valor inicial del campo "Monto recibido" de un abono por revisar:
// - abono viejo con monto: ese monto;
// - sin cuotas o última cuota: el monto está forzado (todo el saldo), se precarga;
// - cuotas normales y sin monto: vacío, el admin lo escribe.
export function getInitialReviewAmount(
  submission,
  { installmentsEnabled, isLast, remainingBalance }
) {
  if (submission?.amount != null) return String(submission.amount);
  if (!installmentsEnabled || isLast) return remainingBalance > 0 ? String(remainingBalance) : '';
  return '';
}

// Devuelve la clave de traducción del error, o '' si el monto es válido para aprobar.
export function getReviewAmountError(rawAmount, { installmentsEnabled, isLast, remainingBalance }) {
  const text = String(rawAmount ?? '').trim();
  if (!/^\d+(\.\d{1,2})?$/.test(text)) return 'label_installment_min';
  const amount = Number(text);
  if (amount <= 0) return 'label_installment_min';
  if (amount > remainingBalance) return 'label_installment_max';
  if ((!installmentsEnabled || isLast) && amount !== remainingBalance)
    return 'label_installment_last';
  return '';
}
