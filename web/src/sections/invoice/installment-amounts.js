// Ruta relativa con extensión: este archivo corre con `node --test`, sin Vite.
// eslint-disable-next-line import/extensions
import { isAccountActive } from '../../utils/bank-account.js';

// Reglas puras de los abonos (cuotas). Sin React ni i18n para poder probarlas con `node --test`.
//
// El jugador NO elige montos: solo sube el comprobante y el abono queda con `amount: null`
// ("monto por definir"). El admin escribe el monto real al revisar. Los abonos viejos pueden
// traer `amount` (lo que el jugador escribió en su momento): se muestra precargado.

// Saldo = total - abonado, redondeado a 2 decimales: la resta de flotantes puede dar 50.05000000000001
// y eso haría fallar la comparación "debe cubrir todo el saldo" de la última cuota. Nunca es negativo.
export function getRemainingBalance(total, paid) {
  const balance = Math.round((Number(total || 0) - Number(paid || 0)) * 100) / 100;
  return Math.max(balance, 0);
}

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
  if (/^\d+\.\d{3,}$/.test(text)) return 'label_installment_decimals';
  if (!/^\d+(\.\d{1,2})?$/.test(text)) return 'label_installment_min';
  const amount = Number(text);
  if (amount <= 0) return 'label_installment_min';
  if (amount > remainingBalance) return 'label_installment_max';
  if ((!installmentsEnabled || isLast) && amount !== remainingBalance)
    return 'label_installment_last';
  return '';
}

// Resumen de cuotas para mostrar al jugador y al admin. Usadas = aprobadas + en revisión (un
// abono rechazado libera su cuota), igual que `isLastInstallment`.
// `state`: 'paid' (saldo en 0) | 'exhausted' (sin cuotas y con saldo) | 'last' (la siguiente es la
// última: el admin cerrará el saldo completo) | 'open'.
export function getInstallmentSummary({ maxInstallments, submissions, remainingBalance }) {
  const max = Number(maxInstallments) || 0;
  const used = (submissions || []).filter((s) => s?.status !== 'rejected').length;
  const left = Math.max(max - used, 0);

  let state = 'open';
  if (remainingBalance <= 0) state = 'paid';
  else if (left === 0) state = 'exhausted';
  else if (left === 1) state = 'last';

  return { max, used, left, state };
}

// Historial de abonos: el más reciente primero.
export function sortSubmissionsByDate(submissions) {
  const time = (s) => (s?.submittedAt ? new Date(s.submittedAt).getTime() || 0 : 0);
  return [...(submissions || [])].sort((a, b) => time(b) - time(a));
}

// Cuenta del club donde entra el dinero de un abono aprobado (solo admin).
// Solo se ofrecen las cuentas activas. Por defecto: la última cuenta usada en este cobro si sigue
// activa; si no, la primera cuenta activa; si el club no tiene ninguna, '' (se aprueba sin cuenta).
export function getDefaultReviewAccountId(bankAccounts, lastAccountId) {
  const active = (bankAccounts || []).filter(isAccountActive);
  if (lastAccountId && active.some((account) => account.id === lastAccountId)) return lastAccountId;
  return active[0]?.id || '';
}

// Clave de traducción del error de la cuenta, o '' si se puede aprobar. Con cuentas activas es
// obligatorio elegir una; sin cuentas se aprueba sin cuenta (comportamiento anterior).
export function getReviewAccountError(bankAccounts, selectedAccountId) {
  const active = (bankAccounts || []).filter(isAccountActive);
  if (active.length === 0) return '';
  return active.some((account) => account.id === selectedAccountId)
    ? ''
    : 'label_installment_account_required';
}
