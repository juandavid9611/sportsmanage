// La API responde 409 "Needs another admin: the requester cannot approve their own expense" cuando el
// espacio tiene más de un admin y quien aprueba es quien pidió el egreso. Se detecta aquí (función pura,
// sin React) para mostrar el mismo mensaje claro en el detalle y en la lista.
export function isNeedsAnotherAdminError(error) {
  return error?.status === 409 && /another admin/i.test(error?.message || '');
}

export function getApproveErrorMessage(error, t) {
  return isNeedsAnotherAdminError(error)
    ? t('label_expense_needs_other_admin')
    : error?.message || t('label_finanzas_load_error');
}
