// Resumen financiero: filtros <-> URL y links de "Ver detalle" a las demás vistas (puro, `node --test`).
//
//   /dashboard/finanzas/summary?periodo=mes|mes_anterior|trimestre|anio|personalizado&desde=&hasta=&categoria=&cuenta=
//
// Cada número del resumen lleva a su vista de detalle con los mismos filtros en la URL:
//   Movimientos             /dashboard/finanzas/movimientos?tipo=cobros,ingresos,egresos&clase=&desde=&hasta=&categoria=&cuenta=
//                           (la plata que entró o salió por el día en que se movió: lo que suman ingresos y egresos)
//   Cobros (Pagos Totales)  /dashboard/invoice?status=&start=&end=&fecha=vencimiento&categoria=<id|todas>
//                           (lo facturado por vencimiento: tasa de recaudo, cartera y conciliación)
//   Otros ingresos          /dashboard/finanzas/ingresos?desde=&hasta=&categoria=&cuenta=
//   Egresos                 /dashboard/finanzas?estado=&desde=&hasta=&categoria=&cuenta=
//   Cuentas                 /dashboard/finanzas/accounts?cuenta=<id>  (abre los movimientos de esa cuenta)
// Valores inválidos en la URL se ignoran: una URL editada a mano nunca rompe la página.

export const PERIOD_PRESETS = ['mes', 'mes_anterior', 'trimestre', 'anio', 'personalizado'];
export const ALL = 'all';
export const CLUB_SCOPE = 'todas'; // Pagos Totales: cobros de todas las categorías del club

const DASHBOARD = '/dashboard';
const ID_RE = /^[\w-]{1,100}$/;

export function isIsoDate(text) {
  if (typeof text !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(text)) return false;
  const [y, m, d] = text.split('-').map(Number);
  const date = new Date(Date.UTC(y, m - 1, d));
  return date.getUTCFullYear() === y && date.getUTCMonth() === m - 1 && date.getUTCDate() === d;
}

const pad = (n) => String(n).padStart(2, '0');
const iso = (y, m, d) => `${y}-${pad(m)}-${pad(d)}`;
const lastDay = (y, m) => new Date(Date.UTC(y, m, 0)).getUTCDate();

// 'YYYY-MM-DD' de hoy en Bogotá (la API calcula los periodos con esa hora, no con la del navegador).
export function clubToday(now = new Date()) {
  return now.toLocaleDateString('en-CA', { timeZone: 'America/Bogota' });
}

// { from, to } de un preset; `today` = 'YYYY-MM-DD' (hora del club).
export function presetRange(preset, today) {
  const [y, m] = today.split('-').map(Number);
  if (preset === 'mes_anterior') {
    const py = m === 1 ? y - 1 : y;
    const pm = m === 1 ? 12 : m - 1;
    return { from: iso(py, pm, 1), to: iso(py, pm, lastDay(py, pm)) };
  }
  if (preset === 'trimestre') {
    const first = Math.floor((m - 1) / 3) * 3 + 1;
    return { from: iso(y, first, 1), to: iso(y, first + 2, lastDay(y, first + 2)) };
  }
  if (preset === 'anio') return { from: iso(y, 1, 1), to: iso(y, 12, 31) };
  return { from: iso(y, m, 1), to: iso(y, m, lastDay(y, m)) };
}

const getter = (searchParams) => (key) =>
  searchParams && searchParams.get ? searchParams.get(key) : null;

const validId = (value) => (value && ID_RE.test(value) ? value : null);

// Estado de los filtros del resumen desde la URL (siempre completo).
export function parseSummaryParams(searchParams, today) {
  const get = getter(searchParams);
  let preset = PERIOD_PRESETS.includes(get('periodo')) ? get('periodo') : 'mes';
  let range = presetRange(preset, today);
  if (preset === 'personalizado') {
    const from = get('desde');
    const to = get('hasta');
    if (isIsoDate(from) && isIsoDate(to) && from <= to) range = { from, to };
    else preset = 'mes';
  }
  return {
    preset,
    from: range.from,
    to: range.to,
    categoryId: validId(get('categoria')) || ALL,
    bankAccountId: validId(get('cuenta')) || ALL,
  };
}

// Query params del resumen (solo lo que difiere del valor por defecto).
export function serializeSummaryParams({ preset, from, to, categoryId, bankAccountId }) {
  const params = {};
  if (preset && preset !== 'mes') params.periodo = preset;
  if (preset === 'personalizado') {
    params.desde = from;
    params.hasta = to;
  }
  if (categoryId && categoryId !== ALL) params.categoria = categoryId;
  if (bankAccountId && bankAccountId !== ALL) params.cuenta = bankAccountId;
  return params;
}

// Parámetros para GET /finance/summary.
export function summaryQuery({ from, to, categoryId, bankAccountId }) {
  const query = { date_from: from, date_to: to };
  if (categoryId && categoryId !== ALL) query.workspace_id = categoryId;
  if (bankAccountId && bankAccountId !== ALL) query.bank_account_id = bankAccountId;
  return query;
}

function withQuery(path, params) {
  const entries = Object.entries(params).filter(
    ([, v]) => v !== null && v !== undefined && v !== ''
  );
  if (!entries.length) return path;
  return `${path}?${new URLSearchParams(entries).toString()}`;
}

const realId = (id) => (id && id !== ALL ? id : null);

// ── links de detalle ───────────────────────────────────────────────────────

// Cobros: el resumen agrupa los cobros por fecha de vencimiento (si no tienen, la de creación) y por toda la
// categoría elegida (o el club entero), así que la lista se abre igual.
export function chargesLink({ status, from, to, categoryId, tipo } = {}) {
  return withQuery(`${DASHBOARD}/invoice`, {
    status,
    tipo,
    start: from,
    end: to,
    fecha: from && to ? 'vencimiento' : null,
    categoria: realId(categoryId) || CLUB_SCOPE,
  });
}

export function incomesLink({ from, to, categoryId, bankAccountId, tipo } = {}) {
  return withQuery(`${DASHBOARD}/finanzas/ingresos`, {
    tipo,
    desde: from,
    hasta: to,
    categoria: realId(categoryId),
    cuenta: realId(bankAccountId),
  });
}

export function expensesLink({ status, from, to, categoryId, bankAccountId, tipo } = {}) {
  return withQuery(`${DASHBOARD}/finanzas`, {
    estado: status,
    tipo,
    desde: from,
    hasta: to,
    categoria: realId(categoryId),
    cuenta: realId(bankAccountId),
  });
}

export function accountLink(bankAccountId) {
  return withQuery(`${DASHBOARD}/finanzas/accounts`, { cuenta: realId(bankAccountId) });
}

// Movimientos: la plata que entró (cobros abonados a una cuenta, otros ingresos) o salió (pagos de egresos) por el día
// en que se movió. Es la misma base de ingresos y egresos del resumen, así el número y la lista coinciden.
export const MOVEMENT_KINDS = { cobros: 'charge', ingresos: 'income', egresos: 'expense' };
const KIND_PARAM = Object.fromEntries(
  Object.entries(MOVEMENT_KINDS).map(([param, kind]) => [kind, param])
);

export function movementsLink({ kinds, type, from, to, categoryId, bankAccountId } = {}) {
  return withQuery(`${DASHBOARD}/finanzas/movimientos`, {
    tipo:
      (kinds || [])
        .map((kind) => KIND_PARAM[kind])
        .filter(Boolean)
        .join(',') || null,
    clase: type || null,
    desde: from,
    hasta: to,
    categoria: realId(categoryId),
    cuenta: realId(bankAccountId),
  });
}

// Estado de la vista de movimientos desde la URL (por defecto el mes actual de `today`).
export function parseMovementsParams(searchParams, today) {
  const get = getter(searchParams);
  const from = get('desde');
  const to = get('hasta');
  const range =
    isIsoDate(from) && isIsoDate(to) && from <= to ? { from, to } : presetRange('mes', today);
  const kinds = (get('tipo') || '')
    .split(',')
    .map((param) => MOVEMENT_KINDS[param.trim()])
    .filter(Boolean);
  return {
    ...range,
    kinds: [...new Set(kinds)],
    type: (get('clase') || '').trim().slice(0, 60) || null,
    categoryId: validId(get('categoria')) || ALL,
    bankAccountId: validId(get('cuenta')) || ALL,
  };
}

// Parámetros para GET /finance/movements.
export function movementsQuery({ from, to, kinds, type, categoryId, bankAccountId }) {
  const query = { date_from: from, date_to: to };
  if (kinds?.length) query.kind = kinds.join(',');
  if (type) query.type = type;
  if (categoryId && categoryId !== ALL) query.workspace_id = categoryId;
  if (bankAccountId && bankAccountId !== ALL) query.bank_account_id = bankAccountId;
  return query;
}

// ── lo que leen las vistas de destino ──────────────────────────────────────

const EXPENSE_STATUSES = ['pendiente', 'aprobado', 'pagado', 'rechazado'];

// Egresos: ?estado=&tipo=&desde=&hasta=&categoria=&cuenta= (fechas = fecha del egreso, tipo = su categoría de gasto).
export function parseExpenseListParams(searchParams) {
  const get = getter(searchParams);
  const from = get('desde');
  const to = get('hasta');
  const hasRange = isIsoDate(from) && isIsoDate(to) && from <= to;
  return {
    status: EXPENSE_STATUSES.includes(get('estado')) ? get('estado') : ALL,
    expenseType: (get('tipo') || '').trim().slice(0, 60) || ALL,
    from: hasRange ? from : null,
    to: hasRange ? to : null,
    categoryId: validId(get('categoria')) || ALL,
    accountId: validId(get('cuenta')) || ALL,
  };
}

// Otros ingresos: ?desde=&hasta=&categoria=&cuenta=&tipo=
export function parseIncomeListParams(searchParams, categories = []) {
  const get = getter(searchParams);
  const from = get('desde');
  const to = get('hasta');
  const hasRange = isIsoDate(from) && isIsoDate(to) && from <= to;
  const tipo = get('tipo');
  return {
    from: hasRange ? from : null,
    to: hasRange ? to : null,
    category: tipo && categories.includes(tipo) ? tipo : ALL,
    workspaceId: validId(get('categoria')) || ALL,
    bankAccountId: validId(get('cuenta')) || ALL,
  };
}

// Pagos Totales: ?categoria=<id|todas> abre los cobros de todo el club (o de esa categoría) en vez de los de la
// categoría en la que está parado el usuario; ?fecha=vencimiento filtra el rango por vencimiento (si no, creación).
export function parseChargeScopeParams(searchParams) {
  const get = getter(searchParams);
  const categoria = get('categoria');
  let scope = null;
  if (categoria === CLUB_SCOPE) scope = ALL;
  else if (validId(categoria)) scope = categoria;
  return { scope, byDueDate: get('fecha') === 'vencimiento' };
}

// Fecha con la que se compara un cobro en el rango: la de vencimiento (si no tiene, la de creación) o la de creación.
export function chargeRangeDate(invoice, byDueDate) {
  return byDueDate ? invoice?.dueDate || invoice?.createDate : invoice?.createDate;
}
