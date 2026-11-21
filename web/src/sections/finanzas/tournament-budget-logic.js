// Presupuesto de un torneo del club (pestaña "Presupuesto" de Torneos del Club, solo admins de
// finanzas del club). Reglas puras, sin React, para probarlas con `node --test`.
//
// La API (GET /club-tournaments/{id}/budget/summary) es la fuente de verdad del esperado y del
// real. Aquí solo se recalcula el ESPERADO del borrador mientras el admin edita (antes de guardar),
// con la misma regla que la API: ingreso = jugadores x precio; una línea cuesta su monto, o monto x
// jugadores si es "por jugador"; utilidad = ingreso - costos; precio de equilibrio = costos /
// jugadores redondeado hacia arriba. Se calcula en centavos para no arrastrar errores de float.

export const MAX_BUDGET_LINES = 50;

const toCents = (value) => Math.round((Number(value) || 0) * 100);
const fromCents = (cents) => cents / 100;

// Total esperado de una línea con `players` jugadores en la plantilla.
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

// Borrador editable a partir de lo que devolvió GET /budget (sin presupuesto: precio 0, sin líneas).
export function budgetToDraft(budget) {
  return {
    pricePerPlayer: Number(budget?.price_per_player) || 0,
    lines: (budget?.lines || []).map((line) => ({
      id: line.id,
      name: line.name || '',
      category: line.category || '',
      amount: Number(line.amount) || 0,
      per_player: !!line.per_player,
      notes: line.notes || '',
    })),
    revision: budget?.revision || 0,
  };
}

// Cuerpo del PUT /budget. Las líneas nuevas (id local `new_...`) van sin id: la API les asigna uno
// estable; las existentes reenvían su id para que los egresos ligados sigan apuntando a ellas.
export function draftToPayload(draft) {
  return {
    price_per_player: Number(draft?.pricePerPlayer) || 0,
    revision: draft?.revision ?? 0,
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

let localSeq = 0;
export function newLocalLineId() {
  localSeq += 1;
  return `new_${Date.now().toString(36)}_${localSeq}`;
}

export function isLocalLineId(id) {
  return typeof id === 'string' && id.startsWith('new_');
}

// Validación de una línea antes de agregarla al borrador (mismas reglas que la API). Devuelve la
// clave i18n-libre del problema (texto en español) o null.
export function lineError(line, categories) {
  if (!(line?.name || '').trim()) return 'Escribí el nombre de la línea';
  if (categories && !categories.includes(line.category)) return 'Elegí una categoría de gasto';
  if (!(Number(line.amount) > 0)) return 'El monto debe ser mayor a cero';
  if (!/^\d+(\.\d{1,2})?$/.test(String(line.amount))) return 'Máximo 2 decimales';
  return null;
}

export function upsertLine(lines, line) {
  const list = lines || [];
  const index = list.findIndex((item) => item.id === line.id);
  if (index === -1) return [...list, line];
  return list.map((item, i) => (i === index ? line : item));
}

export function removeLine(lines, id) {
  return (lines || []).filter((line) => line.id !== id);
}

// ¿El borrador difiere de lo guardado? (para el aviso "cambios sin guardar" y bloquear "Generar cobros")
export function isDraftDirty(draft, budget) {
  const saved = draftToPayload(budgetToDraft(budget));
  const current = draftToPayload(draft);
  return JSON.stringify({ ...saved, revision: 0 }) !== JSON.stringify({ ...current, revision: 0 });
}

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
    out[line.id] = { spent: Number(line.spent) || 0, paid: Number(line.paid) || 0 };
  });
  return out;
}

// Resultado de POST /budget/charges en números para mostrar: creados / ya tenían / sin usuario.
export function chargesResultCounts(result) {
  const skipped = result?.skipped || [];
  const count = (reason) => skipped.filter((row) => row.reason === reason).length;
  return {
    created: (result?.created || []).length,
    alreadyCharged: count('already_charged'),
    noUser: count('no_user'),
    userNotFound: count('user_not_found'),
    errors: (result?.errors || []).length,
  };
}

// Cuerpo de POST /budget/charges a partir del diálogo.
export function chargesPayload({ dueDate, allowInstallments, maxInstallments }) {
  const body = { due_date: dueDate, allow_installments: !!allowInstallments };
  if (allowInstallments) body.max_installments = Number(maxInstallments) || 0;
  return body;
}

export function chargesFormError({ dueDate, allowInstallments, maxInstallments }) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(dueDate || '')) return 'Elegí la fecha de vencimiento';
  if (allowInstallments && !(Number(maxInstallments) >= 2))
    return 'Las cuotas necesitan un máximo de 2 o más';
  return null;
}

// Concepto con el que la API crea los cobros del torneo (se usa para filtrar la lista de cobros).
export function tournamentChargeConcept(tournamentName) {
  return `Torneo ${tournamentName || ''}`.trim();
}

// Enlace a la lista de cobros filtrada por el concepto del torneo (`?name=` lo entiende la lista).
export function tournamentChargesHref(invoiceRoot, tournamentName) {
  return `${invoiceRoot}?name=${encodeURIComponent(tournamentChargeConcept(tournamentName))}`;
}

// Enlace al formulario de egreso con torneo (y línea) preseleccionados.
export function tournamentExpenseHref(newExpensePath, tournamentId, lineId) {
  const params = new URLSearchParams({ tournament_id: tournamentId });
  if (lineId) params.set('tournament_line_id', lineId);
  return `${newExpensePath}?${params.toString()}`;
}

// Formulario de egreso: líneas que se pueden elegir para el torneo seleccionado.
export function tournamentLineOptions(tournaments, tournamentId) {
  return (tournaments || []).find((t) => t.tournament_id === tournamentId)?.lines || [];
}

// Formulario de egreso: torneo/línea iniciales. Al editar mandan los del egreso; al crear, los de la
// URL (enlace "Registrar egreso del torneo"), solo si existen en la lista de torneos del club.
export function initialTournamentSelection({ expense, query, tournaments }) {
  if (expense) {
    return { tournamentId: expense.tournament_id || '', lineId: expense.tournament_line_id || '' };
  }
  const tournamentId = query?.tournament_id || '';
  if (!tournamentId) return { tournamentId: '', lineId: '' };
  if (
    tournaments &&
    tournaments.length &&
    !tournaments.some((t) => t.tournament_id === tournamentId)
  ) {
    return { tournamentId: '', lineId: '' };
  }
  const lineId = query?.tournament_line_id || '';
  const lines = tournamentLineOptions(tournaments, tournamentId);
  return {
    tournamentId,
    lineId: !lines.length || lines.some((l) => l.id === lineId) ? lineId : '',
  };
}
