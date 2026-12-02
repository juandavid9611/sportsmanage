import test from 'node:test';
import assert from 'node:assert/strict';

/* eslint-disable import/extensions */
import {
  jerseyGrid,
  isShopBusy,
  shopErrorCode,
  isJerseyNumber,
  jerseyChoiceFor,
  jerseyStatusKey,
  setJerseyNumber,
  withJerseyNumber,
  isJerseyConflict,
  jerseyNumberError,
  needsJerseyNumber,
  chooseJerseyNumber,
  cartJerseyProblems,
  isSelectableStatus,
  orderJerseyNumbers,
} from './jersey-numbers.js';
/* eslint-enable import/extensions */

const board = (overrides = {}) =>
  Array.from({ length: 100 }, (_, number) => ({ number, status: overrides[number] || 'free' }));

test('numbers are integers 0..99', () => {
  [0, 7, 99].forEach((n) => assert.equal(isJerseyNumber(n), true));
  [-1, 100, 3.5, '7', true, null, undefined, NaN].forEach((n) =>
    assert.equal(isJerseyNumber(n), false)
  );
});

test('only free and mine are selectable', () => {
  assert.deepEqual(
    ['free', 'mine', 'taken', 'reserved', 'unknown', undefined].map(isSelectableStatus),
    [true, true, false, false, false, false]
  );
});

test('grid: 100 cells with status, selectable and the current choice', () => {
  const cells = jerseyGrid(board({ 7: 'taken', 9: 'reserved', 10: 'mine' }), 10);
  assert.equal(cells.length, 100);
  assert.deepEqual(cells[7], { number: 7, status: 'taken', selectable: false, selected: false });
  assert.deepEqual(cells[9], { number: 9, status: 'reserved', selectable: false, selected: false });
  assert.deepEqual(cells[10], { number: 10, status: 'mine', selectable: true, selected: true });
  assert.equal(cells[99].selectable, true);
});

test('grid without the board: nothing can be chosen; an odd status counts as taken', () => {
  assert.equal(
    jerseyGrid(null, 3).every((c) => c.status === 'unknown' && !c.selectable),
    true
  );
  const odd = jerseyGrid([{ number: 4, status: 'weird' }]);
  assert.equal(odd[4].status, 'taken');
  assert.equal(odd[5].status, 'taken'); // missing from the board: never offered
});

test('status keys for the accessible labels', () => {
  assert.equal(jerseyStatusKey('reserved'), 'label_jersey_status_reserved');
  assert.equal(jerseyStatusKey('nope'), 'label_jersey_status_unknown');
});

const CART = [
  { id: 'full', lineId: 'full::a', quantity: 1 },
  { id: 'full', lineId: 'full::b', quantity: 1, jerseyNumber: 7 },
  { id: 'gorra', quantity: 2 },
];

test('cart: combo lines need a number, simple products never', () => {
  assert.equal(needsJerseyNumber(CART[0]), true);
  assert.equal(needsJerseyNumber(CART[2]), false);
  assert.deepEqual(cartJerseyProblems(CART, board()), {
    missing: ['full::a'],
    blocked: [],
    ok: false,
  });
  const chosen = setJerseyNumber(CART, 'full::a', 0);
  assert.equal(chosen[0].jerseyNumber, 0);
  assert.equal(chosen[1].jerseyNumber, 7);
  assert.equal(setJerseyNumber(CART, 'gorra', 5)[2].jerseyNumber, undefined);
  assert.equal(cartJerseyProblems(chosen, board()).ok, true);
});

test('cart: a number someone else got meanwhile is blocked', () => {
  const chosen = setJerseyNumber(CART, 'full::a', 9);
  assert.deepEqual(cartJerseyProblems(chosen, board({ 7: 'taken' })).blocked, ['full::b']);
  assert.deepEqual(cartJerseyProblems(chosen, board({ 9: 'reserved' })).blocked, ['full::a']);
  assert.equal(cartJerseyProblems(chosen, board({ 7: 'mine' })).ok, true);
  assert.equal(cartJerseyProblems(chosen, null).ok, true); // board not loaded: the server decides
});

test('combo page: the number is required and must be available', () => {
  assert.equal(jerseyNumberError(null, board()), 'label_combo_jersey_required');
  assert.equal(jerseyNumberError(undefined, null), 'label_combo_jersey_required');
  assert.equal(jerseyNumberError(7, board({ 7: 'taken' })), 'label_jersey_number_unavailable');
  assert.equal(jerseyNumberError(9, board({ 9: 'reserved' })), 'label_jersey_number_unavailable');
  assert.equal(jerseyNumberError(10, board({ 10: 'mine' })), null);
  assert.equal(jerseyNumberError(0, board()), null);
  assert.equal(jerseyNumberError(7, null), null); // board not loaded: the server decides
});

test('combo page: blocked numbers cannot be selected', () => {
  const empty = { number: null, workspaceId: 'male' };
  const b = board({ 7: 'taken', 9: 'reserved', 10: 'mine' });
  assert.deepEqual(chooseJerseyNumber(empty, b, 7, 'male'), empty);
  assert.deepEqual(chooseJerseyNumber(empty, b, 9, 'male'), empty);
  assert.deepEqual(chooseJerseyNumber(empty, null, 3, 'male'), empty); // nothing known yet
  assert.deepEqual(chooseJerseyNumber(empty, b, 100, 'male'), empty);
  assert.deepEqual(chooseJerseyNumber(empty, b, 10, 'male'), { number: 10, workspaceId: 'male' });
  assert.deepEqual(chooseJerseyNumber(empty, b, 0, 'male'), { number: 0, workspaceId: 'male' });
});

test('combo page: the number is cleared when the category changes', () => {
  const choice = { number: 7, workspaceId: 'male' };
  assert.equal(jerseyChoiceFor(choice, 'male'), choice);
  assert.deepEqual(jerseyChoiceFor(choice, 'master'), { number: null, workspaceId: 'master' });
  assert.deepEqual(jerseyChoiceFor(null, 'male'), { number: null, workspaceId: 'male' });
});

test('combo page: the number goes into the cart line, which the cart then validates', () => {
  const line = { id: 'full', lineId: 'full::x', quantity: 1 };
  const withNumber = withJerseyNumber(line, { number: 7, workspaceId: 'male' });
  assert.equal(withNumber.jerseyNumber, 7);
  assert.equal('jerseyNumber' in withJerseyNumber(line, { number: null }), false);
  assert.equal(cartJerseyProblems([withNumber], board()).ok, true);
  // taken between the combo page and the cart: flagged, "Generar orden" blocked
  assert.deepEqual(cartJerseyProblems([withNumber], board({ 7: 'taken' })).blocked, ['full::x']);
  // an old line without a number can still be fixed in the cart
  assert.equal(setJerseyNumber([line], 'full::x', 3)[0].jerseyNumber, 3);
});

test('order numbers and the conflict error', () => {
  const order = { items: [{ jerseyNumber: 7 }, { jerseyNumber: 7 }, { jerseyNumber: 0 }, {}] };
  assert.deepEqual(orderJerseyNumbers(order), [7, 0]);
  assert.deepEqual(orderJerseyNumbers(null), []);
  const taken = { status: 409, detail: 'JERSEY_TAKEN: El número de camiseta 7 ya no está disponible' };
  assert.equal(shopErrorCode(taken), 'JERSEY_TAKEN');
  assert.equal(isJerseyConflict(taken), true);
  assert.equal(isShopBusy(taken), false);
  // the text alone no longer decides: only the marker
  assert.equal(isJerseyConflict({ status: 409, message: 'El número de camiseta 7' }), false);
  assert.equal(isJerseyConflict({ status: 409, message: 'Stock insuficiente' }), false);
  assert.equal(isJerseyConflict({ ...taken, status: 400 }), false);
  const busy = { status: 409, message: 'SHOP_BUSY: Hay mucha demanda en este momento' };
  assert.equal(isShopBusy(busy), true);
  assert.equal(shopErrorCode({ status: 409, detail: 'Stock insuficiente: otro pedido' }), null);
});
