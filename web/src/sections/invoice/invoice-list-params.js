// Lógica pura de la lista de cobros del admin (sin React ni i18n, para probarla con `node --test`):
// - filtros, orden y paginación <-> query params de la URL;
// - cobros "por revisar" (abono en revisión) y el siguiente de la lista actual.
//
// Los valores inválidos de la URL se ignoran y caen al valor por defecto: una URL editada a mano
// nunca debe romper la lista.

export const STATUS_VALUES = ['all', 'approval_pending', 'pending', 'partial', 'overdue', 'paid'];
export const SORTABLE_COLUMNS = [
  'createDate',
  'paymentRequestNumber',
  'price',
  'status',
  'concept',
  'dueDate',
];
export const ROWS_PER_PAGE_OPTIONS = [5, 10, 25];

export const LIST_DEFAULTS = {
  name: '',
  status: 'all',
  service: [],
  category: [], // tipo de cobro (category del cobro): tienda, entrenos, torneos...
  startDate: null, // 'YYYY-MM-DD'
  endDate: null, // 'YYYY-MM-DD'
  page: 0, // base 0; en la URL va base 1
  rowsPerPage: 5,
  orderBy: 'createDate',
  order: 'asc',
  reviewId: null,
};

// Parámetros que esta lista posee: al escribir la URL solo se tocan estos, el resto se conserva.
export const LIST_PARAM_KEYS = [
  'name',
  'status',
  'service',
  'tipo',
  'start',
  'end',
  'page',
  'rows',
  'sort',
  'revisar',
];

const MAX_TEXT = 200;
const MAX_SERVICES = 20;

function isValidIsoDate(text) {
  if (typeof text !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(text)) return false;
  const [year, month, day] = text.split('-').map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  return (
    date.getUTCFullYear() === year && date.getUTCMonth() === month - 1 && date.getUTCDate() === day
  );
}

function parsePositiveInt(text) {
  if (typeof text !== 'string' || !/^\d{1,6}$/.test(text)) return null;
  const value = Number(text);
  return value >= 1 ? value : null;
}

// `searchParams`: URLSearchParams (o cualquier objeto con `get`). Devuelve siempre un objeto
// completo, con los valores por defecto donde la URL no trae nada válido.
export function parseListParams(searchParams) {
  const get = (key) => (searchParams && searchParams.get ? searchParams.get(key) : null);
  const result = { ...LIST_DEFAULTS, service: [], category: [] };

  const name = get('name');
  if (name && name.trim()) result.name = name.slice(0, MAX_TEXT);

  const status = get('status');
  if (STATUS_VALUES.includes(status)) result.status = status;

  const service = get('service');
  if (service) {
    result.service = [
      ...new Set(
        service
          .split(',')
          .map((item) => item.trim())
          .filter(Boolean)
      ),
    ].slice(0, MAX_SERVICES);
  }

  const tipo = get('tipo');
  if (tipo) {
    result.category = [
      ...new Set(
        tipo
          .split(',')
          .map((item) => item.trim())
          .filter(Boolean)
      ),
    ].slice(0, MAX_SERVICES);
  }

  const start = get('start');
  const end = get('end');
  if (isValidIsoDate(start)) result.startDate = start;
  if (isValidIsoDate(end)) result.endDate = end;

  const page = parsePositiveInt(get('page'));
  if (page) result.page = page - 1;

  const rows = parsePositiveInt(get('rows'));
  if (rows && ROWS_PER_PAGE_OPTIONS.includes(rows)) result.rowsPerPage = rows;

  const sort = get('sort');
  if (sort) {
    const [orderBy, order] = sort.split(':');
    if (SORTABLE_COLUMNS.includes(orderBy) && (order === 'asc' || order === 'desc')) {
      result.orderBy = orderBy;
      result.order = order;
    }
  }

  const reviewId = get('revisar');
  if (reviewId && /^[\w-]{1,100}$/.test(reviewId)) result.reviewId = reviewId;

  return result;
}

// Convierte el estado de la lista a { clave: valor } solo con lo que difiere del valor por defecto.
export function serializeListParams(state) {
  const params = {};
  const name = (state.name || '').trim();
  if (name) params.name = name.slice(0, MAX_TEXT);
  if (state.status && state.status !== LIST_DEFAULTS.status && STATUS_VALUES.includes(state.status))
    params.status = state.status;
  if (state.service?.length) params.service = state.service.join(',');
  if (state.category?.length) params.tipo = state.category.join(',');
  if (isValidIsoDate(state.startDate)) params.start = state.startDate;
  if (isValidIsoDate(state.endDate)) params.end = state.endDate;
  if (state.page > 0) params.page = String(state.page + 1);
  if (state.rowsPerPage && state.rowsPerPage !== LIST_DEFAULTS.rowsPerPage)
    params.rows = String(state.rowsPerPage);
  if (state.orderBy !== LIST_DEFAULTS.orderBy || state.order !== LIST_DEFAULTS.order)
    params.sort = `${state.orderBy}:${state.order}`;
  if (state.reviewId) params.revisar = state.reviewId;
  return params;
}

// Aplica `serializeListParams` sobre unos query params existentes: quita las claves de la lista y
// escribe las nuevas; las claves ajenas se conservan. Devuelve un URLSearchParams nuevo.
export function mergeListParams(searchParams, state) {
  const next = new URLSearchParams(searchParams);
  LIST_PARAM_KEYS.forEach((key) => next.delete(key));
  Object.entries(serializeListParams(state)).forEach(([key, value]) => next.set(key, value));
  return next;
}

// La página pedida puede quedar fuera de rango (URL vieja, lista que aún carga o con menos filas):
// se usa la última página válida para mostrar sin tocar el valor guardado.
export function clampPage(page, total, rowsPerPage) {
  const lastPage = Math.max(Math.ceil(total / rowsPerPage) - 1, 0);
  return Math.min(Math.max(page, 0), lastPage);
}

// ----------------------------------------------------------------------
// Revisión rápida

// Un cobro tiene un abono esperando revisión exactamente cuando su estado es approval_pending
// (la API lo pone al recibir un comprobante y lo quita al aprobar/rechazar).
export function isPendingReview(row) {
  return row?.status === 'approval_pending';
}

export function countPendingReview(rows) {
  return (rows || []).filter(isPendingReview).length;
}

// Siguiente cobro por revisar dentro de la lista ACTUAL (filtrada y ordenada).
// Es el siguiente por revisar después de `currentId`; si no hay, vuelve al principio (los anteriores
// también quedaron por revisar). Nunca devuelve el mismo cobro. Si `currentId` no está en la lista
// (cobro filtrado fuera), empieza por el principio. Sin ninguno: null.
export function getNextPendingReviewId(rows, currentId) {
  const list = rows || [];
  const currentIndex = list.findIndex((row) => row.id === currentId);
  const ordered = [...list.slice(currentIndex + 1), ...list.slice(0, Math.max(currentIndex, 0))];
  return ordered.find((row) => isPendingReview(row) && row.id !== currentId)?.id ?? null;
}

// ----------------------------------------------------------------------
// Sincronía con la URL (atrás/adelante, clic en el menú "Cobros")

// Huella del estado de la lista tal como quedaría en la URL: dos estados con la misma huella se ven igual.
export function listParamsSignature(state) {
  return JSON.stringify(serializeListParams(state));
}

// La URL cambia por dos motivos: la escribe la propia lista (su huella ya es `lastSignature`) o alguien
// navega (atrás/adelante, el menú "Cobros" sin query). Devuelve null si la URL ya coincide con lo último
// que la lista escribió o leyó; si no, el estado que trae la URL y su huella para aplicarlo. Los parámetros
// ajenos a la lista no cuentan.
export function getExternalListState(searchParams, lastSignature) {
  const state = parseListParams(searchParams);
  const signature = listParamsSignature(state);
  return signature === lastSignature ? null : { state, signature };
}

export const NAME_DEBOUNCE_MS = 400;

// Cuánto esperar antes de escribir la URL: solo escribir en el buscador espera (no se escribe en cada
// tecla); cualquier otro cambio, o el buscador junto con otro, se escribe al instante.
export function getUrlWriteDelay(searchParams, state) {
  const current = searchParams.toString();
  if (mergeListParams(searchParams, state).toString() === current) return 0;
  const withUrlName = { ...state, name: parseListParams(searchParams).name };
  return mergeListParams(searchParams, withUrlName).toString() === current ? NAME_DEBOUNCE_MS : 0;
}

// ----------------------------------------------------------------------
// Tipo de cobro: la `category` de cada cobro (las órdenes de la tienda llegan como 'order').

// Llave i18n del nombre de cada tipo conocido; un tipo desconocido se muestra tal cual.
const PAYMENT_TYPE_LABELS = {
  order: 'label_payment_type_shop',
  Entrenos: 'category_trainings',
  monthly: 'label_payment_type_monthly',
  Indumentarias: 'category_gear',
  Torneos: 'tournaments',
  Sansiones: 'category_sanctions',
  tournament_fine: 'category_tournament_fine',
};

export function paymentTypeLabelKey(type) {
  return PAYMENT_TYPE_LABELS[type] || null;
}

// Tipos presentes en los cobros cargados, con cuántos hay de cada uno; la tienda primero, luego por cantidad.
export function paymentTypeOptions(invoices) {
  const counts = new Map();
  (invoices || []).forEach((invoice) => {
    const type = (invoice?.category || '').trim();
    if (type) counts.set(type, (counts.get(type) || 0) + 1);
  });
  return [...counts.entries()]
    .map(([value, count]) => ({ value, count }))
    .sort(
      (a, b) =>
        (b.value === 'order') - (a.value === 'order') ||
        b.count - a.count ||
        a.value.localeCompare(b.value)
    );
}

export function matchesPaymentType(invoice, types) {
  return !types?.length || types.includes((invoice?.category || '').trim());
}
