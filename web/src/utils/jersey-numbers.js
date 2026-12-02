// Shop jersey numbers (pure, no React; `node --test`). A player plays with one shirt number 0..99, unique inside
// a category (workspace). Every combo line of the cart needs one; the API keeps the numbers of each workspace
// (GET /shop/jersey-numbers?workspace_id= answers [{ number, status }] with status free | taken | reserved |
// mine) and checks them again when the order is created (409 when someone else got it first).

export const JERSEY_NUMBER_MIN = 0;
export const JERSEY_NUMBER_MAX = 99;

export const JERSEY_STATUSES = ['free', 'mine', 'taken', 'reserved'];

const SELECTABLE = new Set(['free', 'mine']);

export function isJerseyNumber(value) {
  return Number.isInteger(value) && value >= JERSEY_NUMBER_MIN && value <= JERSEY_NUMBER_MAX;
}

// free and mine can be chosen; taken / reserved (for someone else) and unknown cannot.
export function isSelectableStatus(status) {
  return SELECTABLE.has(status);
}

// The 100 cells of the selector: { number, status, selectable, selected }. Without the board (loading or error)
// every cell is 'unknown' and nothing can be chosen.
export function jerseyGrid(board, selected) {
  const byNumber = new Map((board || []).map((row) => [row.number, row.status]));
  const cells = [];
  for (let number = JERSEY_NUMBER_MIN; number <= JERSEY_NUMBER_MAX; number += 1) {
    const known = byNumber.get(number);
    let status = 'unknown';
    if (board) status = JERSEY_STATUSES.includes(known) ? known : 'taken';
    cells.push({ number, status, selectable: isSelectableStatus(status), selected: number === selected });
  }
  return cells;
}

// i18n key of a cell's accessible label ("7, libre", "7, ocupado"...).
export function jerseyStatusKey(status) {
  return `label_jersey_status_${JERSEY_STATUSES.includes(status) ? status : 'unknown'}`;
}

// A combo line of the cart (lineId) needs a number; a simple product never takes one.
export function needsJerseyNumber(item) {
  return !!item?.lineId;
}

const keyOf = (item) => item?.lineId || item?.id;

// Combo lines without a number (`missing`) and with one that the board now shows as taken or reserved for
// someone else (`blocked`, e.g. after a 409 or a change of category), by cart key.
export function cartJerseyProblems(items, board) {
  const statuses = new Map((board || []).map((row) => [row.number, row.status]));
  const missing = [];
  const blocked = [];
  (items || []).filter(needsJerseyNumber).forEach((item) => {
    if (!isJerseyNumber(item.jerseyNumber)) missing.push(keyOf(item));
    else if (board && !isSelectableStatus(statuses.get(item.jerseyNumber)))
      blocked.push(keyOf(item));
  });
  return { missing, blocked, ok: !missing.length && !blocked.length };
}

// The cart with `number` on the combo line `key` (other lines untouched).
export function setJerseyNumber(items, key, number) {
  return (items || []).map((item) =>
    keyOf(item) === key && needsJerseyNumber(item) ? { ...item, jerseyNumber: number } : item
  );
}

// The numbers of an order (its combo lines), without repeats, in order.
export function orderJerseyNumbers(order) {
  const out = [];
  (order?.items || []).forEach((item) => {
    if (isJerseyNumber(item?.jerseyNumber) && !out.includes(item.jerseyNumber))
      out.push(item.jerseyNumber);
  });
  return out;
}

// The API starts some 409 details with a stable code ("JERSEY_TAKEN: El número..."); null when there is none.
export function shopErrorCode(error) {
  const text = typeof error?.detail === 'string' ? error.detail : error?.message || '';
  const match = /^([A-Z][A-Z_]+):\s/.exec(text);
  return match ? match[1] : null;
}

// POST /orders answered 409 because a jersey number is no longer available.
export function isJerseyConflict(error) {
  return error?.status === 409 && shopErrorCode(error) === 'JERSEY_TAKEN';
}

// 409 under a burst of orders (nothing was written): just try again.
export function isShopBusy(error) {
  return error?.status === 409 && shopErrorCode(error) === 'SHOP_BUSY';
}
