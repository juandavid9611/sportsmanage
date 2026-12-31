// Reglas puras del presupuesto mensual (sin React ni i18n para probarlas con `node --test`).
//
// Modelo: un catálogo de conceptos (category, name, unit_cost, kind = egreso o 'income') y, por mes, una fila
// por concepto con su cantidad y su precio de ESE mes. Un "plan" es { [itemId]: { quantity, unit_cost } }.
// Los conceptos se agrupan solos: categoría (Cancha, Servicios...) -> bloque (operación, administración...).
//
// Los torneos van APARTE (Daniel, 2026-12-28): cada uno tiene su presupuesto en Finanzas > Torneos y no entra en
// el mes a mes del club. Los dos usan estas mismas reglas; `clubOnly` deja lo que sí es del mes.

export const PLAYER_CHARGES = 'Cobros a jugadores';
export const TOURNAMENTS = 'Torneos';

// Bloques: solo organizan la pantalla, no se guardan. El orden es el de la barra de reparto.
export const BLOCKS = [
  { id: 'operation', categories: ['Cancha', 'Entrenador', 'Arbitraje', 'Transporte', 'Multas'] },
  { id: 'gear', categories: ['Indumentaria'] },
  { id: 'competition', categories: [TOURNAMENTS] },
  { id: 'admin', categories: ['Servicios', 'Otros'] },
];
export const CLUB_BLOCKS = BLOCKS.filter((block) => block.id !== 'competition');
// En un torneo la inscripción va primero. (El orden también está validado para que los colores vecinos no se confundan.)
export const TOURNAMENT_BLOCKS = ['competition', 'gear', 'operation', 'admin'].map((id) =>
  BLOCKS.find((block) => block.id === id)
);

export const blockOf = (category) =>
  BLOCKS.find((block) => block.categories.includes(category))?.id || 'admin';

export const isIncome = (item) => item?.kind === 'income';

// ¿Es de un torneo? Lo ligado a uno y lo que se registró en la categoría Torneos sin ligarlo. Sirve para egresos,
// cobros y conceptos del presupuesto.
export const isTournamentRow = (row) =>
  !!(row?.tournament_id || row?.tournamentId) || row?.category === TOURNAMENTS;

export const clubOnly = (rows) => (rows || []).filter((row) => !isTournamentRow(row));

// Mismo nombre aunque cambien mayúsculas, tildes o espacios.
export const nameKey = (text) =>
  (text || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .join(' ');

const conceptKey = (category, name) => `${category}|${nameKey(name)}`;

// El concepto con ese nombre en todo el club (los nombres no se repiten por categoría y lado): el activo o, si no
// hay, el archivado.
export function findConcept(items, { kind, category, name }) {
  const same = (items || []).filter(
    (item) =>
      isIncome(item) === (kind === 'income') &&
      conceptKey(item.category, item.name) === conceptKey(category, name)
  );
  return same.find((item) => item.is_active) || same[0] || null;
}

// Con el filtro en una categoría del club, el primer concepto de `lines` que ya es de OTRA: escribirlo cambiaría
// un presupuesto que no se está viendo. null = se puede guardar. Sin filtro (`workspaceId` vacío) nada es ajeno.
export function foreignConcept({ lines, items, workspaceId }) {
  if (!workspaceId) return null;
  return (
    lines
      .map((line) => items.find((item) => item.id === line.itemId) || findConcept(items, line))
      .find((item) => item && item.workspace_id !== workspaceId) || null
  );
}

const sum = (rows, pick) => rows.reduce((total, row) => total + (Number(pick(row)) || 0), 0);

// ----------------------------------------------------------------------
// Meses ('YYYY-MM')

export function shiftMonth(month, delta) {
  const [year, mon] = month.split('-').map(Number);
  const date = new Date(Date.UTC(year, mon - 1 + delta, 1));
  return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, '0')}`;
}

// Día que propone "Registrar egreso" desde el seguimiento de `month`: hoy o, en un mes que ya pasó, su último día.
export function expenseDateFor(month, today) {
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(month || '') || month >= today.slice(0, 7)) return today;
  const [year, mon] = month.split('-').map(Number);
  return new Date(Date.UTC(year, mon, 0)).toISOString().slice(0, 10);
}

export const previousMonth = (month) => shiftMonth(month, -1);

// Últimos `count` meses cerrados antes de `month`. El mes en curso no cuenta: está incompleto y bajaría el promedio.
export function closedMonths(month, currentMonth, count = 3) {
  const first = month < currentMonth ? month : currentMonth;
  return Array.from({ length: count }, (_, index) => shiftMonth(first, -1 - index));
}

// ----------------------------------------------------------------------
// Plan del mes

// Filas de la API -> plan. Una fila sin precio propio sigue el del catálogo.
export function rowsToPlan(rows, items) {
  const priceOf = Object.fromEntries((items || []).map((item) => [item.id, item.unit_cost]));
  const plan = {};
  (rows || []).forEach((row) => {
    if (!(row.quantity > 0) || !(row.item_id in priceOf)) return;
    plan[row.item_id] = {
      quantity: row.quantity,
      unit_cost: Number(row.unit_cost ?? priceOf[row.item_id]) || 0,
    };
  });
  return plan;
}

// Total que propone el formulario de egreso (precio x cantidad), o null si no debe tocarlo: sin precio, o porque la
// persona ya escribió otro (`total` distinto de `proposed`, el último que puso el formulario).
export function proposedExpenseTotal({ total, proposed, price, quantity }) {
  const current = Number(total) || 0;
  if (!(price > 0) || !(quantity > 0) || (current > 0 && current !== proposed)) return null;
  return Math.round(price * quantity);
}

export const lineAmount = (line) => (line ? line.quantity * line.unit_cost : 0);

// Cuerpo del PUT /budget-quantities (cantidad 0 = quitar del mes).
export function planToRows(plan) {
  return Object.entries(plan).map(([itemId, line]) =>
    line.quantity
      ? { item_id: itemId, quantity: line.quantity, unit_cost: line.unit_cost }
      : { item_id: itemId, quantity: 0 }
  );
}

export function planTotals(items, plan) {
  const blocks = Object.fromEntries(BLOCKS.map((block) => [block.id, 0]));
  let income = 0;
  let expense = 0;
  (items || []).forEach((item) => {
    const amount = lineAmount(plan[item.id]);
    if (isIncome(item)) income += amount;
    else {
      expense += amount;
      blocks[blockOf(item.category)] += amount;
    }
  });
  return { income, expense, blocks };
}

// ----------------------------------------------------------------------
// Movimientos reales, con una sola forma: { itemId, category, name, amount, quantity, workspaceId }

// Egresos que cuentan como gasto: los no rechazados.
export function expenseMovements(expenses) {
  return (expenses || [])
    .filter((expense) => expense.status !== 'rechazado')
    .map((expense) => ({
      itemId: expense.budget_item_id || null,
      category: expense.category || 'Otros',
      name: (expense.subcategory || '').trim(),
      amount: Number(expense.total_amount) || 0,
      quantity: Number(expense.budget_quantity) || 0,
      workspaceId: expense.workspace_id,
    }));
}

// Nombre del concepto de un cobro según su `category`. Es un dato (se guarda como nombre), no un texto traducible.
const CHARGE_NAMES = {
  Sansiones: 'Sanciones',
  Indumentarias: 'Indumentaria',
  tournament_fine: 'Multas de torneo',
  order: 'Tienda',
};
export const chargeName = (category) =>
  CHARGE_NAMES[category] || (category || '').trim() || 'Otros cobros';

// Cobros e ingresos del mes. `amountOf` decide qué se suma de cada cobro: lo abonado (real) o el total (facturado).
export function incomeMovements({ paymentRequests, incomes, amountOf }) {
  const charges = (paymentRequests || [])
    .filter((request) => request.status !== 'canceled')
    .map((request) => ({
      itemId: null,
      category: PLAYER_CHARGES,
      name: chargeName(request.category),
      amount: Number(amountOf(request)) || 0,
      quantity: 0,
      workspaceId: request.group,
    }));
  const others = (incomes || [])
    .filter((income) => !income.voided)
    .map((income) => ({
      itemId: null,
      category: income.category || 'Otros',
      name: income.category || 'Otros',
      amount: Number(income.amount) || 0,
      quantity: 0,
      workspaceId: income.workspace_id,
    }));
  return [...charges, ...others].filter((movement) => movement.amount > 0);
}

// A qué concepto pertenece un movimiento: el que tiene ligado; si no, el de la misma categoría que se llame igual
// que su subcategoría. null = queda en la categoría, "sin concepto".
function finder(items) {
  const byId = new Map(items.map((item) => [item.id, item]));
  const byName = new Map(items.map((item) => [conceptKey(item.category, item.name), item]));
  return (movement) =>
    byId.get(movement.itemId) ||
    (movement.name && byName.get(conceptKey(movement.category, movement.name))) ||
    null;
}

// ----------------------------------------------------------------------
// Lo de torneos que pasó en el mes: se muestra aparte, no suma al presupuesto del club. `unlinked` = egresos de la
// categoría Torneos que no dicen de cuál torneo son; `looseCharges` = cobros iguales (no suman en ningún torneo).
export function tournamentsAside({ expenses, paymentRequests, amountOf }) {
  const spent = (expenses || []).filter(
    (row) => row.status !== 'rechazado' && isTournamentRow(row)
  );
  const charged = (paymentRequests || []).filter(
    (row) => row.status !== 'canceled' && isTournamentRow(row)
  );
  return {
    spent: sum(spent, (row) => row.total_amount),
    received: sum(charged, amountOf),
    unlinked: spent.filter((row) => !row.tournament_id).length,
    looseCharges: charged.filter((row) => !row.tournamentId),
  };
}

// ----------------------------------------------------------------------
// Seguimiento: planeado vs real, por categoría y por concepto

// % de avance (0-100 para la barra). Plan 0 con gasto > 0 se pinta lleno.
export function progressPercent(spent, budgeted) {
  if (!(budgeted > 0)) return spent > 0 ? 100 : 0;
  return Math.min(100, Math.max(0, (spent / budgeted) * 100));
}

const status = (planned, actual) => ({
  planned,
  actual,
  remaining: planned - actual,
  progress: progressPercent(actual, planned),
  over: actual > planned,
});

// items: conceptos de UN lado (egresos o ingresos). Todo movimiento cuenta en su categoría aunque no tenga concepto.
export function trackPlan({ items, plan, movements }) {
  const planned = (items || []).filter((item) => plan[item.id]?.quantity > 0);
  const find = finder(planned);
  const groups = new Map();
  const group = (category) => {
    if (!groups.has(category)) {
      groups.set(category, { category, concepts: [], loose: { amount: 0, count: 0 } });
    }
    return groups.get(category);
  };

  const concepts = new Map();
  planned.forEach((item) => {
    const concept = { item, planned: lineAmount(plan[item.id]), actual: 0 };
    concepts.set(item.id, concept);
    group(item.category).concepts.push(concept);
  });
  (movements || []).forEach((movement) => {
    const item = find(movement);
    if (item) concepts.get(item.id).actual += movement.amount;
    else {
      const { loose } = group(movement.category);
      loose.amount += movement.amount;
      loose.count += 1;
    }
  });

  const categories = [...groups.values()]
    .map(({ category, concepts: rows, loose }) => ({
      category,
      loose,
      concepts: rows
        .map((row) => ({ item: row.item, ...status(row.planned, row.actual) }))
        .sort((a, b) => b.planned - a.planned),
      ...status(
        sum(rows, (r) => r.planned),
        sum(rows, (r) => r.actual) + loose.amount
      ),
    }))
    .sort((a, b) => b.planned - a.planned || b.actual - a.actual);
  return {
    categories,
    totals: status(
      sum(categories, (c) => c.planned),
      sum(categories, (c) => c.actual)
    ),
  };
}

// ----------------------------------------------------------------------
// Propuestas. Una línea: { key, itemId (null = concepto nuevo), kind, category, name, workspaceId, quantity,
// unit_cost, recurring }. Nada se guarda hasta que el usuario la usa.

export const roundMoney = (value) => {
  const step = value >= 100000 ? 10000 : 1000;
  return Math.max(1000, Math.round(value / step) * step);
};

// Repetir un mes ya planeado, con sus cantidades y precios. Un concepto archivado no se repite.
export function proposeFromPlan(items, plan) {
  return (items || [])
    .filter((item) => item.is_active && plan[item.id]?.unit_cost > 0)
    .map((item) => ({
      key: item.id,
      itemId: item.id,
      kind: isIncome(item) ? 'income' : 'expense',
      category: item.category,
      name: item.name,
      workspaceId: item.workspace_id,
      ...plan[item.id],
      recurring: true,
    }));
}

function mostCommon(values) {
  const counts = new Map();
  values.filter(Boolean).forEach((value) => counts.set(value, (counts.get(value) || 0) + 1));
  return [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] || null;
}

// Según lo que pasó: agrupa los movimientos de varios meses en conceptos y promedia. `months` = una lista de
// movimientos por mes (con `exact`, el precio no se redondea y el total se conserva); los meses sin ningún movimiento no cuentan. Lo que se vio en un solo mes queda como puntual.
export function proposeFromHistory({ kind, items, months, exact = false }) {
  const used = months.filter((movements) => movements.length);
  if (!used.length) return [];
  const active = (items || []).filter(
    (item) => item.is_active && isIncome(item) === (kind === 'income')
  );
  const find = finder(active);
  const groups = new Map();

  used.forEach((movements, monthIndex) =>
    movements.forEach((movement) => {
      const item = find(movement);
      const category = item?.category || movement.category;
      const name = item?.name || movement.name || movement.category;
      const key = conceptKey(category, name);
      if (!groups.has(key))
        groups.set(key, { key: `${kind}|${key}`, item, category, name, rows: [] });
      groups.get(key).rows.push({ ...movement, monthIndex });
    })
  );

  return [...groups.values()]
    .map(({ key, item, category, name, rows }) => {
      const seen = new Set(rows.map((row) => row.monthIndex)).size;
      const recurring = used.length === 1 || seen > 1;
      const divisor = recurring ? used.length : 1;
      const total = sum(rows, (row) => row.amount) / divisor;
      // Cantidad: en ingresos, cuántos cobros se pagan al mes; en egresos, solo si todos la traen anotada.
      let quantity = 1;
      if (category === PLAYER_CHARGES) quantity = Math.round(rows.length / divisor);
      else if (rows.every((row) => row.quantity > 0)) {
        quantity = Math.round(sum(rows, (row) => row.quantity) / divisor);
      }
      quantity = Math.max(1, quantity);
      // Precios distintos bajo un nombre: sin un precio entero que dé el total, queda 1 x total.
      if (exact && !Number.isInteger(total / quantity)) quantity = 1;
      return {
        key,
        itemId: item?.id || null,
        kind,
        category,
        name,
        workspaceId: item?.workspace_id || mostCommon(rows.map((row) => row.workspaceId)),
        quantity,
        unit_cost: exact ? total / quantity : roundMoney(total / quantity),
        recurring,
      };
    })
    .sort((a, b) => lineAmount(b) - lineAmount(a));
}

// Sube o baja los egresos de una propuesta (0.05 = +5 %). Los ingresos no se tocan.
export function adjustProposal(lines, percent) {
  if (!percent) return lines;
  return lines.map((line) =>
    line.kind === 'income'
      ? line
      : { ...line, unit_cost: roundMoney(line.unit_cost * (1 + percent)) }
  );
}

export function proposalTotals(lines) {
  const items = lines.map((line) => ({ ...line, id: line.key }));
  return planTotals(items, Object.fromEntries(items.map((line) => [line.id, line])));
}

// Promedio mensual por concepto y por categoría, para comparar mientras se planea.
export function monthlyAverages({ items, months }) {
  const used = months.filter((movements) => movements.length);
  const byItem = {};
  const byCategory = {};
  const find = finder(items || []);
  used.flat().forEach((movement) => {
    const item = find(movement);
    const category = item?.category || movement.category;
    const share = movement.amount / used.length;
    byCategory[category] = (byCategory[category] || 0) + share;
    if (item) byItem[item.id] = (byItem[item.id] || 0) + share;
  });
  return { byItem, byCategory };
}
