// Ingresos del club (Finanzas > Ingresos). Reglas puras, sin React, para probarlas con `node --test`.
// Misma lista y reglas que la API (api/schemas/finance_constants.py INCOME_CATEGORIES, services/income_service.py):
// monto > 0 con máx. 2 decimales, fecha no futura (máx. mañana), categoría de la lista, detalle obligatorio,
// cuenta activa, categoría del club (todo ingreso tiene una, como los cobros y los egresos). Los montos se suman en
// centavos para no arrastrar errores de float.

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

// 'YYYY-MM-DD' de hoy en Bogotá: la API valida "máximo mañana" con la hora del club, no la del navegador.
export function clubToday(now = new Date()) {
  return now.toLocaleDateString('en-CA', { timeZone: 'America/Bogota' });
}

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
  if (!form.workspaceId) return 'label_income_error_club_category';
  return null;
}

function addDays(isoDate, days) {
  const d = new Date(`${isoDate}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

// ¿El error de guardar es un conflicto de edición (otro admin lo cambió o lo anuló)? Solo entonces se recarga el
// formulario; otros 409 (p. ej. "Bank account is inactive") se muestran sin perder lo que el admin escribió.
export function isEditConflict(error) {
  return error?.status === 409 && /changed|voided/i.test(error?.message || '');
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
  {
    month = 'all',
    category = 'all',
    bankAccountId = 'all',
    workspaceId = 'all',
    from = null, // rango 'YYYY-MM-DD' (inclusive), p. ej. desde el Resumen financiero
    to = null,
  } = {}
) {
  return (incomes || []).filter(
    (i) =>
      (month === 'all' || (i.date || '').startsWith(month)) &&
      (!from || (i.date || '') >= from) &&
      (!to || (i.date || '') <= to) &&
      (category === 'all' || i.category === category) &&
      (bankAccountId === 'all' || i.bank_account_id === bankAccountId) &&
      (workspaceId === 'all' || i.workspace_id === workspaceId)
  );
}

// "Ingresos vs. egresos" del Resumen financiero (todo ya filtrado por la categoría elegida):
// - Cobros pagados: `paidAmount` de cada cobro no cancelado (un cobro 'partial' u 'overdue' con abonos
//   aprobados ya tiene plata real cobrada).
// - Otros ingresos: los de Finanzas > Ingresos, sin anulados.
// - Egresos pagados: `paid_amount` de todo egreso no rechazado (un 'aprobado' puede tener cuotas pagadas).
export function incomeVsExpense({ paymentRequests, expenses, incomes }) {
  const sumCents = (rows, pick) => (rows || []).reduce((acc, row) => acc + cents(pick(row)), 0);
  const payment = sumCents(
    (paymentRequests || []).filter((item) => item.status !== 'canceled'),
    (item) => item.paidAmount
  );
  const other = sumCents(
    (incomes || []).filter((item) => !item.voided),
    (item) => item.amount
  );
  const expensePaid = sumCents(
    (expenses || []).filter((item) => item.status !== 'rechazado'),
    (item) => item.paid_amount
  );
  return {
    paymentIncome: payment / 100,
    otherIncome: other / 100,
    totalIncome: (payment + other) / 100,
    totalExpensePaid: expensePaid / 100,
    netBalance: (payment + other - expensePaid) / 100,
  };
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
