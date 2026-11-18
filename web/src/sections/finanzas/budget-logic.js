// Reglas puras del presupuesto mensual (sin React ni i18n para probarlas con `node --test`).
//
// Modelo: un catálogo de ítems fijos (category, name, unit_cost, is_active) y, por mes, una cantidad
// por ítem (quantity >= 1 = el ítem aplica ese mes; sin fila = no aplica). Lo presupuestado de un
// ítem es unit_cost x quantity; lo gastado sale de los egresos que llevan ese budget_item_id.
//
// Una "selección" es un objeto { [itemId]: quantity } (cantidad 0 o ausente = no incluido).

/* eslint-disable import/extensions */
import { getPaidAmount } from '../../utils/payment-request.js';
/* eslint-enable import/extensions */

// ----------------------------------------------------------------------
// Meses ('YYYY-MM')

// 'YYYY-MM' de una fecha 'YYYY-MM-DD' (o ISO). null si no es una fecha usable.
export function toMonthKey(date) {
  if (typeof date !== 'string') return null;
  const key = date.slice(0, 7);
  return /^\d{4}-(0[1-9]|1[0-2])$/.test(key) ? key : null;
}

export function previousMonth(month) {
  const [year, mon] = month.split('-').map(Number);
  const prev = new Date(Date.UTC(year, mon - 2, 1));
  return `${prev.getUTCFullYear()}-${String(prev.getUTCMonth() + 1).padStart(2, '0')}`;
}

// ----------------------------------------------------------------------
// Selección de ítems del mes

// Lista de la API [{item_id, quantity}] -> { [itemId]: quantity }
export function quantitiesToSelection(quantities) {
  const selection = {};
  (quantities || []).forEach((row) => {
    const quantity = Number(row.quantity) || 0;
    if (quantity > 0) selection[row.item_id] = quantity;
  });
  return selection;
}

function normalized(selection) {
  return Object.entries(selection || {})
    .filter(([, quantity]) => Number(quantity) > 0)
    .sort(([a], [b]) => a.localeCompare(b));
}

export function isSameSelection(a, b) {
  return JSON.stringify(normalized(a)) === JSON.stringify(normalized(b));
}

// Marca o desmarca un ítem. Al marcar parte en 1; al desmarcar la cantidad se descarta.
export function toggleItem(selection, itemId, included) {
  const next = { ...selection };
  if (included) next[itemId] = next[itemId] > 0 ? next[itemId] : 1;
  else delete next[itemId];
  return next;
}

// Cambia la cantidad de un ítem incluido. Cantidad inválida o < 1 se ignora (queda como estaba);
// los decimales se redondean hacia abajo (la API exige enteros).
export function setItemQuantity(selection, itemId, quantity) {
  const value = Math.floor(Number(quantity));
  if (!Number.isFinite(value) || value < 1) return selection;
  return { ...selection, [itemId]: value };
}

// "Copiar del mes anterior": toma las cantidades del mes anterior solo de ítems activos hoy
// (un ítem desactivado ya no se presupuesta).
export function copySelection(previousQuantities, items) {
  const active = new Set((items || []).filter((item) => item.is_active).map((item) => item.id));
  const selection = {};
  Object.entries(quantitiesToSelection(previousQuantities)).forEach(([itemId, quantity]) => {
    if (active.has(itemId)) selection[itemId] = quantity;
  });
  return selection;
}

// Cuerpo del PUT /budget-quantities: una línea por ítem activo (0 = quitar del mes). Los ítems
// desactivados no se mandan para no borrar el histórico de meses pasados.
export function selectionToPayload(selection, items) {
  return (items || [])
    .filter((item) => item.is_active)
    .map((item) => ({ item_id: item.id, quantity: Number(selection?.[item.id]) || 0 }));
}

// ----------------------------------------------------------------------
// Gastado real

// Egresos que cuentan como gasto del mes: no rechazados y con fecha dentro del mes. El campo de
// fecha del egreso es `expense_date` (YYYY-MM-DD); `status === 'rechazado'` nunca movió plata.
export function filterMonthExpenses(expenses, month) {
  return (expenses || []).filter(
    (expense) => expense.status !== 'rechazado' && toMonthKey(expense.expense_date) === month
  );
}

// ----------------------------------------------------------------------
// Cómo vamos: presupuestado vs gastado

// % de avance (0-100 para la barra). Presupuesto 0 con gasto > 0 se pinta lleno.
export function progressPercent(spent, budgeted) {
  if (!(budgeted > 0)) return spent > 0 ? 100 : 0;
  return Math.min(100, Math.max(0, (spent / budgeted) * 100));
}

// items: catálogo; selection: { itemId: quantity }; expenses: TODOS los egresos (se filtra el mes).
// Devuelve las filas de los ítems incluidos, el gasto "fuera de presupuesto" (egresos del mes sin
// ítem, o ligados a un ítem que ese mes no está incluido) y los totales.
export function computeBudgetStatus({ items, selection, expenses, month }) {
  const monthExpenses = filterMonthExpenses(expenses, month);
  const included = (items || []).filter((item) => Number(selection?.[item.id]) > 0);
  const includedIds = new Set(included.map((item) => item.id));

  const spentByItem = {};
  const outOfBudget = { amount: 0, count: 0 };
  monthExpenses.forEach((expense) => {
    const amount = Number(expense.total_amount) || 0;
    if (expense.budget_item_id && includedIds.has(expense.budget_item_id)) {
      const current = spentByItem[expense.budget_item_id] || { amount: 0, quantity: 0 };
      current.amount += amount;
      current.quantity += Number(expense.budget_quantity) || 0;
      spentByItem[expense.budget_item_id] = current;
    } else {
      outOfBudget.amount += amount;
      outOfBudget.count += 1;
    }
  });

  const rows = included.map((item) => {
    const quantity = Number(selection[item.id]);
    const budgeted = (Number(item.unit_cost) || 0) * quantity;
    const spent = spentByItem[item.id]?.amount || 0;
    return {
      item,
      quantity,
      budgeted,
      spent,
      spentQuantity: spentByItem[item.id]?.quantity || 0,
      remaining: budgeted - spent,
      progress: progressPercent(spent, budgeted),
      over: spent > budgeted,
    };
  });

  const budgeted = rows.reduce((sum, row) => sum + row.budgeted, 0);
  const spent = rows.reduce((sum, row) => sum + row.spent, 0);
  return {
    rows,
    outOfBudget,
    totals: {
      budgeted,
      spent,
      remaining: budgeted - spent,
      progress: progressPercent(spent, budgeted),
      over: spent > budgeted,
      // Todo lo que salió en el mes, dentro y fuera del presupuesto.
      spentAll: spent + outOfBudget.amount,
    },
  };
}

// ----------------------------------------------------------------------
// Cobros del mes (ingresos)

// Cobros creados en el mes (sin los cancelados): lo que se espera cobrar y lo ya cobrado (abonos
// aprobados). Igual que la pantalla vieja, el mes es el de creación del cobro (`createDate`).
export function summarizeCollections(paymentRequests, month) {
  const matching = (paymentRequests || []).filter(
    (request) => request.status !== 'canceled' && toMonthKey(request.createDate) === month
  );
  const expected = matching.reduce((sum, request) => sum + (Number(request.totalAmount) || 0), 0);
  const collected = matching.reduce((sum, request) => sum + getPaidAmount(request), 0);
  return {
    count: matching.length,
    expected,
    collected,
    pending: Math.max(expected - collected, 0),
    progress: progressPercent(collected, expected),
  };
}
