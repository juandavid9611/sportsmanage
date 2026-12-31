// Torneos de Finanzas (Finanzas > Torneos, solo admins de finanzas del club). Reglas puras, sin
// React, para probarlas con `node --test`.
//
// Un torneo de Finanzas es el registro PROPIO del club para presupuestar un torneo (inscripción,
// DT, otros costos, jugadores esperados y precio por jugador) y comparar con lo real (cobros y
// egresos del torneo). No depende de "Torneos del Club" (plantilla, partidos).
//
// La API (GET /finance-tournaments/{id}/summary) es la fuente de verdad del esperado y del real.
// Aquí solo se recalcula el ESPERADO del borrador mientras el admin edita (antes de guardar), con la
// misma regla que la API: ingreso = jugadores esperados x precio; una línea cuesta su monto, o monto
// x jugadores si es "por jugador"; utilidad = ingreso - costos; precio de equilibrio = costos /
// jugadores redondeado hacia arriba. Se calcula en centavos para no arrastrar errores de float.

// eslint-disable-next-line import/extensions
import { nameKey, PLAYER_CHARGES } from './budget-logic.js';

export const MAX_TOURNAMENT_LINES = 50;

// Los validadores y etiquetas de este archivo no traducen: devuelven CLAVES de i18n (string) o
// { key, values } con interpolación. El componente las pasa por t() con translateMessage.
export function translateMessage(t, message) {
  if (!message) return '';
  return typeof message === 'string' ? t(message) : t(message.key, message.values);
}

export const TOURNAMENT_STATUS_OPTIONS = [
  { value: 'planeado', labelKey: 'label_finance_tournament_status_planned', color: 'info' },
  { value: 'en_curso', labelKey: 'label_finance_tournament_status_in_progress', color: 'warning' },
  { value: 'cerrado', labelKey: 'label_finance_tournament_status_closed', color: 'default' },
];

export function tournamentStatusOption(status) {
  return (
    TOURNAMENT_STATUS_OPTIONS.find((option) => option.value === status) ||
    TOURNAMENT_STATUS_OPTIONS[0]
  );
}

const toCents = (value) => Math.round((Number(value) || 0) * 100);
const fromCents = (cents) => cents / 100;

// Total esperado de una línea con `players` jugadores esperados.
export function lineExpectedTotal(line, players) {
  const cents = toCents(line?.amount);
  return fromCents(line?.per_player ? cents * (Number(players) || 0) : cents);
}

export function computeExpected({ pricePerPlayer, lines, players }) {
  const count = Number(players) || 0;
  const income = toCents(pricePerPlayer) * count;
  const lineTotals = (lines || []).map((line) => ({
    ...line,
    expected_total: lineExpectedTotal(line, count),
  }));
  const costs = lineTotals.reduce((sum, line) => sum + toCents(line.expected_total), 0);
  return {
    players: count,
    income: fromCents(income),
    costs: fromCents(costs),
    profit: fromCents(income - costs),
    // Redondeado hacia arriba a la unidad (pesos), igual que la API. Sin jugadores no hay precio.
    breakEvenPrice: count ? Math.ceil(costs / count / 100) : null,
    lines: lineTotals,
  };
}

// ----------------------------------------------------------------------
// Borrador del detalle (datos + líneas) que se guarda de una vez con PUT.

export function tournamentToDraft(tournament) {
  return {
    name: tournament?.name || '',
    workspaceId: tournament?.workspace_id || '',
    startDate: tournament?.start_date || '',
    endDate: tournament?.end_date || '',
    expectedPlayers: Number(tournament?.expected_players) || 0,
    pricePerPlayer: Number(tournament?.price_per_player) || 0,
    notes: tournament?.notes || '',
    lines: (tournament?.lines || []).map((line) => ({
      id: line.id,
      name: line.name || '',
      category: line.category || '',
      amount: Number(line.amount) || 0,
      per_player: !!line.per_player,
      notes: line.notes || '',
    })),
    revision: tournament?.revision || 0,
  };
}

// Cuerpo del PUT. Las líneas nuevas (id local `new_...`) van sin id: la API les asigna uno estable;
// las existentes reenvían su id para que los egresos ligados sigan apuntando a ellas. El estado no
// va aquí: se cambia aparte (statusPayload).
export function draftToPayload(draft) {
  return {
    revision: draft?.revision ?? 0,
    name: (draft?.name || '').trim(),
    workspace_id: draft?.workspaceId || null,
    start_date: draft?.startDate || null,
    end_date: draft?.endDate || null,
    expected_players: Math.max(0, Math.trunc(Number(draft?.expectedPlayers) || 0)),
    price_per_player: Number(draft?.pricePerPlayer) || 0,
    notes: (draft?.notes || '').trim(),
    lines: (draft?.lines || []).map((line) => {
      const out = {
        name: (line.name || '').trim(),
        category: line.category,
        amount: Number(line.amount) || 0,
        per_player: !!line.per_player,
      };
      if (line.id && !isLocalLineId(line.id)) out.id = line.id;
      const notes = (line.notes || '').trim();
      if (notes) out.notes = notes;
      return out;
    }),
  };
}

export function statusPayload(tournament, status) {
  return { revision: tournament?.revision ?? 0, status };
}

// Problemas de los datos del torneo (mismas reglas que la API): clave de i18n, o null.
export function tournamentFormError({ name, startDate, endDate, expectedPlayers, pricePerPlayer }) {
  if (!(name || '').trim()) return 'label_finance_tournament_err_name';
  const players = Number(expectedPlayers);
  if (!Number.isInteger(players) || players < 0 || players > 10000)
    return 'label_finance_tournament_err_players';
  if (!(Number(pricePerPlayer) >= 0)) return 'label_finance_tournament_err_price_negative';
  if (!/^\d+(\.\d{1,2})?$/.test(String(Number(pricePerPlayer) || 0)))
    return 'label_finance_tournament_err_price_decimals';
  if (startDate && endDate && endDate < startDate)
    return 'label_finance_tournament_err_end_before_start';
  return null;
}

// ----------------------------------------------------------------------
// Diálogo "Nuevo torneo" = presupuesto previo: costo del torneo (inscripción), DT, otros costos
// desglosados (cada uno con su descripción) y jugadores esperados. Cada costo mayor a cero queda
// como una línea fija del torneo; los "otros" usan su descripción como nombre de la línea.

export const QUICK_COST_LINES = [
  {
    key: 'tournamentCost',
    name: 'Inscripción del torneo',
    category: 'Torneos',
    errorKey: 'label_finance_tournament_err_quick_tournament_cost',
  },
  {
    key: 'coachCost',
    name: 'DT',
    category: 'Entrenador',
    errorKey: 'label_finance_tournament_err_quick_coach_cost',
  },
];
export const OTHER_COST_CATEGORY = 'Otros';

let otherSeq = 0;
export function newOtherCost() {
  otherSeq += 1;
  return { id: `other_${otherSeq}`, description: '', amount: 0 };
}

export function updateOtherCost(list, id, patch) {
  return (list || []).map((row) => (row.id === id ? { ...row, ...patch } : row));
}

export function removeOtherCost(list, id) {
  return (list || []).filter((row) => row.id !== id);
}

export function otherCostsTotal(list) {
  return (
    (list || []).reduce((sum, row) => sum + Math.round((Number(row.amount) || 0) * 100), 0) / 100
  );
}

export function quickBudgetLines(form) {
  const fixed = QUICK_COST_LINES.filter((line) => Number(form?.[line.key]) > 0).map((line) => ({
    name: line.name,
    category: line.category,
    amount: Number(form[line.key]),
    per_player: false,
  }));
  const others = (form?.otherCosts || [])
    .filter((row) => Number(row.amount) > 0)
    .map((row) => ({
      name: (row.description || '').trim() || 'Otros',
      category: OTHER_COST_CATEGORY,
      amount: Number(row.amount),
      per_player: false,
    }));
  return [...fixed, ...others];
}

// Totales del presupuesto previo (mismas reglas que computeExpected).
export function quickBudgetSummary(form) {
  const expected = computeExpected({
    pricePerPlayer: form?.pricePerPlayer,
    lines: quickBudgetLines(form),
    players: form?.expectedPlayers,
  });
  return {
    costs: expected.costs,
    breakEvenPrice: expected.breakEvenPrice,
    income: expected.income,
    profit: expected.profit,
  };
}

const validAmount = (value) => {
  const n = Number(value) || 0;
  return n >= 0 && /^\d+(\.\d{1,2})?$/.test(String(n));
};

// Problemas del presupuesto previo (clave de i18n o { key, values }), o null.
export function quickBudgetError(form) {
  const base = tournamentFormError(form);
  if (base) return base;
  const bad = QUICK_COST_LINES.find((line) => !validAmount(form?.[line.key]));
  if (bad) return bad.errorKey;
  const others = form?.otherCosts || [];
  const badOther = others.findIndex((row) => !validAmount(row.amount));
  if (badOther !== -1)
    return { key: 'label_finance_tournament_err_other_amount', values: { index: badOther + 1 } };
  const unnamed = others.findIndex(
    (row) => Number(row.amount) > 0 && !(row.description || '').trim()
  );
  if (unnamed !== -1)
    return {
      key: 'label_finance_tournament_err_other_description',
      values: { index: unnamed + 1 },
    };
  if (quickBudgetLines(form).length > MAX_TOURNAMENT_LINES)
    return { key: 'label_finance_tournament_err_max_lines', values: { max: MAX_TOURNAMENT_LINES } };
  return null;
}

// Cuerpo de POST /finance-tournaments a partir del diálogo "Nuevo torneo".
export function newTournamentPayload(form) {
  const body = {
    name: (form?.name || '').trim(),
    expected_players: Math.max(0, Math.trunc(Number(form?.expectedPlayers) || 0)),
    price_per_player: Number(form?.pricePerPlayer) || 0,
    lines: quickBudgetLines(form),
  };
  if (form?.workspaceId) body.workspace_id = form.workspaceId;
  if (form?.startDate) body.start_date = form.startDate;
  if (form?.endDate) body.end_date = form.endDate;
  return body;
}

// ----------------------------------------------------------------------
// El borrador visto como un presupuesto (mismas piezas que el del club): un ingreso, "jugadores × precio", y cada
// costo como un concepto. Un costo por jugador tiene como cantidad los jugadores esperados.

export const PLAYERS_ITEM_ID = 'players';
export const UNASSIGNED_COST = 'unassigned';

export function draftToBudget(draft, playersName) {
  const players = Number(draft.expectedPlayers) || 0;
  const items = [
    { id: PLAYERS_ITEM_ID, kind: 'income', category: PLAYER_CHARGES, name: playersName },
    ...draft.lines.map(({ id, name, category }) => ({ id, name, category })),
  ];
  const plan = {
    [PLAYERS_ITEM_ID]: { quantity: players, unit_cost: Number(draft.pricePerPlayer) || 0 },
  };
  draft.lines.forEach((line) => {
    plan[line.id] = { quantity: line.per_player ? players : 1, unit_cost: line.amount };
  });
  return { items, plan };
}

// Precio por jugador para no perder, redondeado hacia arriba a miles: nadie cobra 147.273.
export function priceToBreakEven(draft) {
  const { breakEvenPrice } = computeExpected({
    pricePerPlayer: draft.pricePerPlayer,
    lines: draft.lines,
    players: draft.expectedPlayers,
  });
  if (!breakEvenPrice || breakEvenPrice < 10000) return breakEvenPrice || 0;
  return Math.ceil(breakEvenPrice / 1000) * 1000;
}

// Lo real del resumen de la API, como movimientos. Lo gastado sin costo asignado queda en su propio grupo.
export function summaryMovements(summary) {
  const spent = (summary?.expected?.lines || []).map((line) => ({
    itemId: line.id,
    category: line.category,
    amount: Number(line.spent) || 0,
  }));
  const loose = Number(summary?.real?.unassigned_spent) || 0;
  const collected = Number(summary?.real?.collected) || 0;
  return {
    expense: [...spent, { itemId: null, category: UNASSIGNED_COST, amount: loose }].filter(
      (row) => row.amount > 0
    ),
    income: [{ itemId: PLAYERS_ITEM_ID, category: PLAYER_CHARGES, amount: collected }].filter(
      (row) => row.amount > 0
    ),
  };
}

// Pasar un costo de fijo a por jugador (o al revés) sin cambiar su total.
export function togglePerPlayer(line, perPlayer, players) {
  if (line.per_player === perPlayer) return line;
  const count = Number(players) || 0;
  if (!count) return { ...line, per_player: perPlayer };
  const amount = perPlayer ? line.amount / count : line.amount * count;
  return { ...line, per_player: perPlayer, amount: Math.max(1, Math.round(amount)) };
}

// Costos de otros torneos que este no tiene en la categoría, para escribir menos. El más reciente manda.
export function costSuggestions(tournaments, draft, tournamentId, category) {
  const seen = new Set(draft.lines.map((line) => nameKey(line.name)));
  const out = [];
  (tournaments || [])
    .filter((row) => row.id !== tournamentId)
    .forEach((row) =>
      (row.lines || []).forEach((line) => {
        const key = nameKey(line.name);
        if (line.category !== category || seen.has(key)) return;
        seen.add(key);
        out.push({
          name: line.name,
          unit_cost: Number(line.amount) || 0,
          per_player: !!line.per_player,
          hint: row.name,
        });
      })
    );
  return out;
}

export function copyLines(lines) {
  return (lines || []).map((line) => ({
    id: newLocalLineId(),
    name: line.name,
    category: line.category,
    amount: Number(line.amount) || 0,
    per_player: !!line.per_player,
    notes: line.notes || '',
  }));
}

// Tras guardar, los costos nuevos reciben el id de la API (llegan en el mismo orden en que se enviaron).
export function adoptLineIds(draft, sent, saved) {
  const ids = {};
  sent.lines.forEach((line, index) => {
    if (isLocalLineId(line.id) && saved.lines?.[index]) ids[line.id] = saved.lines[index].id;
  });
  // `localId`: quien abrió el costo antes de guardarse todavía lo conoce por ese id (ver upsertLine).
  return {
    ...draft,
    lines: draft.lines.map((line) =>
      ids[line.id] ? { ...line, id: ids[line.id], localId: line.id } : line
    ),
  };
}

// ----------------------------------------------------------------------
// Líneas de costo

let localSeq = 0;
export function newLocalLineId() {
  localSeq += 1;
  return `new_${Date.now().toString(36)}_${localSeq}`;
}

export function isLocalLineId(id) {
  return typeof id === 'string' && id.startsWith('new_');
}

// Validación de una línea antes de agregarla al borrador (mismas reglas que la API): clave de i18n, o null.
export function lineError(line, categories) {
  if (!(line?.name || '').trim()) return 'label_finance_tournament_err_line_name';
  if (categories && !categories.includes(line.category))
    return 'label_finance_tournament_err_line_category';
  if (!(Number(line.amount) > 0)) return 'label_finance_tournament_err_amount';
  if (!/^\d+(\.\d{1,2})?$/.test(String(line.amount)))
    return 'label_finance_tournament_err_decimals';
  return null;
}

export function upsertLine(lines, line) {
  const list = lines || [];
  const index = list.findIndex((item) => item.id === line.id || item.localId === line.id);
  if (index === -1) return [...list, line];
  return list.map((item, i) => (i === index ? { ...line, id: item.id } : item));
}

export function removeLine(lines, id) {
  return (lines || []).filter((line) => line.id !== id);
}

// ----------------------------------------------------------------------
// Real (resumen de la API)

// Porcentaje para las barras (0..100). Sin meta: 0 (o 100 si ya hay algo).
export function percentOf(value, target) {
  const v = Number(value) || 0;
  const t = Number(target) || 0;
  if (t <= 0) return v > 0 ? 100 : 0;
  return Math.max(0, Math.min(100, (v / t) * 100));
}

// Gasto por línea del resumen de la API, por id de línea.
export function spentByLine(summary) {
  const out = {};
  (summary?.expected?.lines || []).forEach((line) => {
    out[line.id] = {
      spent: Number(line.spent) || 0,
      paid: Number(line.paid) || 0,
      count: Number(line.expenses_count) || 0,
    };
  });
  return out;
}

// Signo de la utilidad para pintarla: verde si gana, rojo si pierde.
export function profitColor(value) {
  const n = Number(value) || 0;
  if (n > 0) return 'success.main';
  if (n < 0) return 'error.main';
  return 'text.primary';
}

// El borrado solo se ofrece sin movimientos; la API decide (409 si hay cobros cancelados o
// egresos rechazados vinculados, que el resumen no cuenta).
export function canOfferDelete(summary) {
  const real = summary?.real;
  return !!real && !Number(real.charges_count) && !Number(real.expenses_count);
}

// ----------------------------------------------------------------------
// Cobros del torneo

// Usuarios del club que se pueden elegir: con al menos una categoría activa; filtro por
// categoría y por texto (nombre o correo), ordenados por nombre.
export function playerOptions(users, { workspaceId, query } = {}) {
  const text = (query || '').trim().toLowerCase();
  return (users || [])
    .filter((user) => (user.memberships || []).length > 0)
    .filter((user) => !workspaceId || user.memberships.some((m) => m.workspace_id === workspaceId))
    .filter(
      (user) =>
        !text ||
        (user.name || '').toLowerCase().includes(text) ||
        (user.email || '').toLowerCase().includes(text)
    )
    .sort((a, b) => (a.name || a.email || '').localeCompare(b.name || b.email || '', 'es'));
}

// Nombre del jugador de un cobro: el nombre ACTUAL del usuario (por id) y, si no está, el guardado en
// el cobro. Los cobros viejos de "Generar cobros" guardaron el correo como nombre: nunca se muestra
// un correo mientras haya un nombre con qué reemplazarlo.
const looksLikeEmail = (value) => (value || '').includes('@');

export function chargePayeeName(charge, usersById) {
  const payee = charge?.paymentRequestTo || {};
  const current = (usersById?.get?.(payee.id || charge?.userId)?.name || '').trim();
  if (current && !looksLikeEmail(current)) return current;
  const stored = (payee.name || '').trim();
  if (stored && !looksLikeEmail(stored)) return stored;
  return current || stored || payee.email || '';
}

// Usuarios que ya tienen un cobro vivo (no cancelado) del torneo: la API no les crea otro.
export function chargedUserIds(charges) {
  return new Set(
    (charges || [])
      .filter((charge) => charge.status !== 'canceled')
      .map((charge) => charge.userId)
      .filter(Boolean)
  );
}

export function toggleSelected(selected, userId) {
  const next = new Set(selected);
  if (next.has(userId)) next.delete(userId);
  else next.add(userId);
  return next;
}

// Marca (o desmarca, si ya estaban todos) los visibles que se pueden elegir.
export function toggleAllVisible(selected, visibleIds, blocked) {
  const selectable = visibleIds.filter((id) => !blocked?.has(id));
  const allOn = selectable.length > 0 && selectable.every((id) => selected.has(id));
  const next = new Set(selected);
  selectable.forEach((id) => (allOn ? next.delete(id) : next.add(id)));
  return next;
}

// "12 elegidos · 20 ya con cobro · 30 esperados" (y si se pasa de lo esperado).
export function selectionSummary({ selected, alreadyCharged, expected }) {
  const total = (Number(selected) || 0) + (Number(alreadyCharged) || 0);
  const exp = Number(expected) || 0;
  return {
    total,
    expected: exp,
    over: exp > 0 && total > exp,
    missing: exp > total ? exp - total : 0,
  };
}

// Resultado de POST /charges en números para mostrar.
export function chargesResultCounts(result) {
  const skipped = result?.skipped || [];
  const count = (reason) => skipped.filter((row) => row.reason === reason).length;
  return {
    created: (result?.created || []).length,
    alreadyCharged: count('already_charged'),
    notMember: count('not_member'),
    userNotFound: count('user_not_found'),
    errors: (result?.errors || []).length,
  };
}

// Cuerpo de POST /charges a partir del diálogo.
export function chargesPayload({
  userIds,
  dueDate,
  allowInstallments,
  maxInstallments,
  workspaceId,
}) {
  const body = {
    user_ids: [...(userIds || [])],
    due_date: dueDate,
    allow_installments: !!allowInstallments,
  };
  if (allowInstallments) body.max_installments = Number(maxInstallments) || 0;
  if (workspaceId) body.workspace_id = workspaceId;
  return body;
}

export function chargesFormError({
  userIds,
  dueDate,
  allowInstallments,
  maxInstallments,
  workspaceId,
}) {
  if (!(userIds && [...userIds].length)) return 'label_finance_tournament_err_charges_players';
  if (!workspaceId) return 'label_finance_tournament_err_charges_category';
  if (!/^\d{4}-\d{2}-\d{2}$/.test(dueDate || ''))
    return 'label_finance_tournament_err_charges_due_date';
  if (allowInstallments && !(Number(maxInstallments) >= 2))
    return 'label_finance_tournament_err_charges_installments';
  return null;
}

const CHARGE_STATUS = {
  paid: { labelKey: 'label_finance_tournament_charge_paid', color: 'success' },
  partial: { labelKey: 'label_finance_tournament_charge_partial', color: 'info' },
  pending: { labelKey: 'label_finance_tournament_charge_pending', color: 'warning' },
  overdue: { labelKey: 'label_finance_tournament_charge_overdue', color: 'error' },
  approval_pending: {
    labelKey: 'label_finance_tournament_charge_approval_pending',
    color: 'secondary',
  },
  canceled: { labelKey: 'label_finance_tournament_charge_canceled', color: 'default' },
};

export function chargeStatusOption(status) {
  return CHARGE_STATUS[status] || { labelKey: null, label: status || '—', color: 'default' };
}

// Lo pagado de un cobro (filas viejas "paid" sin paidAmount cuentan completas, como en la API).
export function chargePaid(charge) {
  if (charge?.paidAmount !== null && charge?.paidAmount !== undefined)
    return Number(charge.paidAmount) || 0;
  return charge?.status === 'paid' ? Number(charge.totalAmount) || 0 : 0;
}

// ----------------------------------------------------------------------
// Formulario de egreso

// Enlace al formulario de egreso con torneo (y línea) preseleccionados.
export function tournamentExpenseHref(newExpensePath, tournamentId, lineId) {
  const params = new URLSearchParams({ tournament_id: tournamentId });
  if (lineId) params.set('tournament_line_id', lineId);
  return `${newExpensePath}?${params.toString()}`;
}

// Líneas que se pueden elegir para el torneo seleccionado.
export function tournamentLineOptions(tournaments, tournamentId) {
  return (tournaments || []).find((t) => t.id === tournamentId)?.lines || [];
}

// Torneo/línea iniciales. Al editar mandan los del egreso; al crear, los de la URL (enlace
// "Registrar egreso"), solo si existen en la lista de torneos del club.
export function initialTournamentSelection({ expense, query, tournaments }) {
  if (expense) {
    return { tournamentId: expense.tournament_id || '', lineId: expense.tournament_line_id || '' };
  }
  const tournamentId = query?.tournament_id || '';
  if (!tournamentId) return { tournamentId: '', lineId: '' };
  if (tournaments && tournaments.length && !tournaments.some((t) => t.id === tournamentId)) {
    return { tournamentId: '', lineId: '' };
  }
  const lineId = query?.tournament_line_id || '';
  const lines = tournamentLineOptions(tournaments, tournamentId);
  return {
    tournamentId,
    lineId: !lines.length || lines.some((l) => l.id === lineId) ? lineId : '',
  };
}

// Mensaje claro cuando la API no tiene la tabla (503: falta desplegar infra en ese entorno).
// `t` es la función de traducción del componente (este archivo no importa i18n).
export function financeTournamentsErrorMessage(error, t) {
  if (error?.status === 503) return t('label_finance_tournament_err_not_deployed');
  return error?.message || t('label_finance_tournament_err_load');
}
