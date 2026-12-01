// Ingresos del club (Finanzas > Ingresos). Reglas puras, sin React, para probarlas con `node --test`.
// Misma lista y reglas que la API (api/schemas/finance_constants.py INCOME_CATEGORIES, services/income_service.py):
// monto > 0 con máx. 2 decimales, fecha no futura (máx. mañana), categoría de la lista, detalle obligatorio,
// cuenta activa. Los montos se suman en centavos para no arrastrar errores de float.

export const INCOME_CATEGORIES = [
  'Patrocinio',
  'Donación',
  'Evento',
  'Rifa',
  'Venta',
  'Alquiler',
  'Intereses',
  'Reembolso',
  'Otros',
];

const cents = (value) => Math.round((Number(value) || 0) * 100);

export function emptyIncomeForm(today) {
  return { date: today, amount: 0, bankAccountId: '', category: '', detail: '', workspaceId: '' };
}

export function incomeToForm(income) {
  return {
    date: income?.date || '',
    amount: Number(income?.amount) || 0,
    bankAccountId: income?.bank_account_id || '',
    category: income?.category || '',
    detail: income?.detail || '',
    workspaceId: income?.workspace_id || '',
  };
}

// Problema del formulario (llave i18n) o null. `today` = 'YYYY-MM-DD' (para la fecha futura).
export function incomeFormError(form, today) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(form?.date || '')) return 'label_income_error_date';
  if (today && form.date > addDays(today, 1)) return 'label_income_error_future';
  const amount = Number(form.amount);
  if (!(amount > 0)) return 'label_income_error_amount';
  if (cents(amount) / 100 !== amount) return 'label_income_error_decimals';
  if (!form.bankAccountId) return 'label_income_error_account';
  if (!INCOME_CATEGORIES.includes(form.category)) return 'label_income_error_category';
  if (!(form.detail || '').trim()) return 'label_income_error_detail';
  return null;
}

function addDays(isoDate, days) {
  const d = new Date(`${isoDate}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

// Cuerpo de POST /incomes. Al editar se manda igual (la API deja como está lo que no cambia).
export function incomePayload(form) {
  return {
    date: form.date,
    amount: Number(form.amount),
    bank_account_id: form.bankAccountId,
    category: form.category,
    detail: (form.detail || '').trim(),
    workspace_id: form.workspaceId || null,
  };
}

// Meses (YYYY-MM) con ingresos, del más reciente al más viejo.
export function incomeMonths(incomes) {
  return [...new Set((incomes || []).map((i) => (i.date || '').slice(0, 7)).filter(Boolean))]
    .sort()
    .reverse();
}

// Filtro en pantalla: mes ('all' o YYYY-MM), categoría, cuenta y categoría del club ('all' = todas).
export function filterIncomes(
  incomes,
  { month = 'all', category = 'all', bankAccountId = 'all', workspaceId = 'all' } = {}
) {
  return (incomes || []).filter(
    (i) =>
      (month === 'all' || (i.date || '').startsWith(month)) &&
      (category === 'all' || i.category === category) &&
      (bankAccountId === 'all' || i.bank_account_id === bankAccountId) &&
      (workspaceId === 'all' || i.workspace_id === workspaceId)
  );
}

// Total y total por categoría (sin anulados), categorías de mayor a menor.
export function summarizeIncomes(incomes) {
  const byCategory = new Map();
  let total = 0;
  (incomes || [])
    .filter((i) => !i.voided)
    .forEach((i) => {
      total += cents(i.amount);
      byCategory.set(i.category, (byCategory.get(i.category) || 0) + cents(i.amount));
    });
  return {
    total: total / 100,
    count: (incomes || []).filter((i) => !i.voided).length,
    byCategory: [...byCategory.entries()]
      .map(([category, value]) => ({ category, total: value / 100 }))
      .sort((a, b) => b.total - a.total),
  };
}
