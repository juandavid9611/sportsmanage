// Mensaje del error al aprobar un egreso (función pura, sin React, para el detalle y la lista).
// El único 409 que queda es "Only pending expenses can be approved": otro admin ya lo aprobó o rechazó
// mientras estaba en pantalla. Se explica traducido; los demás errores muestran su propio mensaje.
export function getApproveErrorMessage(error, t) {
  if (error?.status === 409) return t('label_expense_already_decided');
  return error?.message || t('label_finanzas_load_error');
}
