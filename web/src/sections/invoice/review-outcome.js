// Resultado de aprobar/rechazar un abono, clasificado sin React ni i18n (se prueba con `node --test`).
//
// - ok:       la API aplicó la decisión por primera vez.
// - replayed: la API respondió `replayed: true`: la misma decisión ya estaba registrada (reintento o doble
//             clic); no se aplicó nada nuevo y no debe presentarse como una aprobación nueva.
// - conflict: 409, p. ej. otro admin ya decidió lo contrario; el cobro en pantalla quedó viejo.
// - error:    cualquier otro fallo.

export const REVIEW_OUTCOME = {
  OK: 'ok',
  REPLAYED: 'replayed',
  CONFLICT: 'conflict',
  ERROR: 'error',
};

// `error` es el rechazo de axios (ya normalizado con `status`); `result` es el cuerpo de la respuesta.
export function classifyReviewOutcome({ result, error } = {}) {
  if (error) return error.status === 409 ? REVIEW_OUTCOME.CONFLICT : REVIEW_OUTCOME.ERROR;
  return result?.replayed === true ? REVIEW_OUTCOME.REPLAYED : REVIEW_OUTCOME.OK;
}

// Clave de traducción del aviso; null en `error` (se muestra el mensaje de la API).
export function getReviewMessageKey(outcome, approve) {
  switch (outcome) {
    case REVIEW_OUTCOME.OK:
      return approve ? 'label_installment_approved' : 'label_installment_rejected';
    case REVIEW_OUTCOME.REPLAYED:
      return 'label_review_already_decided';
    case REVIEW_OUTCOME.CONFLICT:
      return 'label_review_conflict';
    default:
      return null;
  }
}

// Con ok y replayed el cobro ya tiene esa decisión: se puede pasar al siguiente. Con conflict o error no.
export function isReviewSettled(outcome) {
  return outcome === REVIEW_OUTCOME.OK || outcome === REVIEW_OUTCOME.REPLAYED;
}
