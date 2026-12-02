import test from 'node:test';
import assert from 'node:assert/strict';

/* eslint-disable import/extensions */
import {
  isCombo,
  cartKey,
  slugKey,
  splitItem,
  orderLine,
  comboLineId,
  itemProduct,
  isLineInCart,
  comboCartLine,
  publishedOnly,
  chooseProduct,
  comboToEditor,
  editorToCombo,
  newEditorItem,
  itemNeedsInput,
  emptySelections,
  selectionErrors,
  suggestItemName,
  comboEditorError,
  componentOptions,
  selectionSummary,
  orderComboSummary,
  selectionsPayload,
  addProductsAsItems,
  changeLineJerseyNumber,
} from './combo-logic.js';
/* eslint-enable import/extensions */

const SIZES = ['S', 'M', 'L', 'XL'];
const CATALOG = [
  { id: 'insc', name: 'Inscripción 2027', sizes: [], personalization: false },
  {
    id: 'unif',
    name: 'Uniforme',
    sizes: SIZES,
    colors: ['Manga corta', 'Manga larga'],
    personalization: true,
  },
  { id: 'medias', name: 'Medias y gemeleras', sizes: ['Única'], personalization: false },
  { id: 'chaq', name: 'Chaqueta', sizes: SIZES, personalization: false },
  { id: 'saco', name: 'Saco', sizes: ['M', 'L'], personalization: false },
  { id: 'base', name: 'BASE', combo: { items: [{ key: 'x' }] } },
];
const byId = (id) => CATALOG.find((p) => p.id === id);

// The FULL combo as the API returns it (each item with its products).
const FULL = {
  items: [
    { key: 'inscripcion', name: 'Inscripción', productIds: [] },
    { key: 'uniforme', name: 'Uniforme', productIds: ['unif'] },
    { key: 'medias', name: 'Medias y gemeleras', productIds: ['medias'] },
    { key: 'chaqueta_saco', name: 'Chaqueta o saco', productIds: ['chaq', 'saco'] },
  ].map((item) => ({ ...item, products: item.productIds.map(byId) })),
  allowInstallments: true,
  maxInstallments: 3,
  paymentDueDate: '2027-01-31',
};

test('admin: component options exclude combos and the product itself, sorted by name', () => {
  assert.deepEqual(
    componentOptions(CATALOG, 'saco').map((p) => p.id),
    ['chaq', 'insc', 'medias', 'unif']
  );
  assert.equal(isCombo(CATALOG[5]), true);
  assert.equal(isCombo(CATALOG[0]), false);
});

test('admin: suggested item names and stable keys', () => {
  assert.equal(suggestItemName(['chaq', 'saco'], CATALOG), 'Chaqueta o Saco');
  assert.equal(suggestItemName(['insc'], CATALOG), 'Inscripción 2027');
  assert.equal(suggestItemName([], CATALOG), '');
  assert.equal(slugKey('Chaqueta o saco'), 'chaqueta_o_saco');
  assert.equal(slugKey('Uniforme', ['uniforme']), 'uniforme_2');
});

test('admin: editor round trip keeps keys and drops the API component details', () => {
  const editor = comboToEditor(FULL);
  assert.equal(editor.items[3].key, 'chaqueta_saco');
  const combo = editorToCombo(editor);
  assert.deepEqual(combo.items[3], {
    key: 'chaqueta_saco',
    name: 'Chaqueta o saco',
    productIds: ['chaq', 'saco'],
  });
  assert.equal(combo.maxInstallments, 3);
  const fresh = editorToCombo({ items: [newEditorItem(['insc'], 'Inscripción')] });
  assert.equal(fresh.items[0].key, 'inscripcion');
  assert.equal(fresh.allowInstallments, false);
  assert.equal(fresh.maxInstallments, null);
});

test('admin: editor validation', () => {
  assert.equal(comboEditorError(comboToEditor(FULL)), null);
  assert.equal(comboEditorError({ items: [] }).key, 'label_combo_error_no_items');
  assert.equal(
    comboEditorError({ items: [newEditorItem(['insc'], ' ')] }).key,
    'label_combo_error_item_name'
  );
  // an item without products is allowed: it only exists in the combo (the registration)
  assert.equal(comboEditorError({ items: [newEditorItem([], 'Inscripción')] }), null);
  assert.equal(
    comboEditorError({ items: [newEditorItem(['a'], 'X'), newEditorItem(['b'], 'x')] }).key,
    'label_combo_error_item_repeated'
  );
  assert.equal(
    comboEditorError({ items: [newEditorItem(['1', '2', '3', '4', '5', '6'], 'X')] }).key,
    'label_combo_error_item_too_many_products'
  );
  assert.equal(
    comboEditorError({ ...comboToEditor(FULL), maxInstallments: 1 }).key,
    'label_combo_error_installments'
  );
});

test('buyer: what each item asks for, and preselection of the only option', () => {
  assert.equal(itemNeedsInput(FULL.items[0]), false); // registration: nothing to choose
  assert.equal(itemNeedsInput(FULL.items[1]), true);
  assert.equal(itemNeedsInput(FULL.items[3]), true);
  const empty = emptySelections(FULL);
  assert.equal(empty.medias.size, 'Única');
  assert.equal(empty.uniforme.productId, 'unif');
  assert.equal(empty.chaqueta_saco.productId, '');
  assert.equal(itemProduct(FULL.items[3], empty.chaqueta_saco), null);
  const errors = selectionErrors(FULL, empty);
  assert.deepEqual(Object.keys(errors).sort(), [
    'chaqueta_saco.product',
    'uniforme.color',
    'uniforme.name',
    'uniforme.size',
  ]); // no uniform number: the jersey number of the cart line is printed
  assert.equal('number' in empty.uniforme, false);
});

test('buyer: changing the product keeps the size only when it exists in the new one', () => {
  let sel = chooseProduct(emptySelections(FULL), FULL.items[3], 'chaq');
  sel = { ...sel, chaqueta_saco: { ...sel.chaqueta_saco, size: 'XL' } };
  assert.equal(chooseProduct(sel, FULL.items[3], 'saco').chaqueta_saco.size, ''); // saco has no XL
  sel = { ...sel, chaqueta_saco: { ...sel.chaqueta_saco, size: 'M' } };
  assert.equal(chooseProduct(sel, FULL.items[3], 'saco').chaqueta_saco.size, 'M');
});

test('buyer: validation like the API, payload and summary', () => {
  const filled = {
    ...emptySelections(FULL),
    uniforme: { productId: 'unif', size: 'M', color: 'Manga larga', name: ' Dani ' },
    chaqueta_saco: { productId: 'saco', size: 'L', name: '' },
  };
  assert.deepEqual(selectionErrors(FULL, filled), {});
  const bad = (uniforme) => selectionErrors(FULL, { ...filled, uniforme });
  assert.equal(
    bad({ ...filled.uniforme, name: 'X'.repeat(16) })['uniforme.name'],
    'label_combo_field_too_long'
  );

  const payload = selectionsPayload(FULL, filled);
  assert.deepEqual(payload, {
    uniforme: { size: 'M', color: 'Manga larga', name: 'Dani' },
    medias: { size: 'Única' },
    chaqueta_saco: { productId: 'saco', size: 'L' },
  });
  const summary = selectionSummary(FULL, payload);
  assert.equal(summary.length, 4);
  assert.deepEqual(summary[0], {
    itemName: 'Inscripción',
    productName: '',
    values: [],
  });
  assert.deepEqual(
    summary[3].values.map((v) => [v.fieldKey, v.value]),
    [
      ['product', 'Saco'],
      ['size', 'L'],
    ]
  );
  assert.deepEqual(
    summary[1].values.map((v) => v.value),
    ['M', 'Manga larga', 'Dani']
  );
});

test('cart: each combo is its own line; order lines carry the selections', () => {
  const a = { uniforme: { number: 10, name: 'Dani' } };
  const b = { uniforme: { name: 'Dani', number: 10 } };
  assert.equal(comboLineId('full', a), comboLineId('full', b));
  assert.notEqual(comboLineId('full', a), comboLineId('full', { uniforme: { number: 7 } }));
  // the jersey number chosen on the combo page: same choices, another number = another line
  assert.notEqual(comboLineId('full', a, 7), comboLineId('full', a, 9));
  assert.equal(comboLineId('full', a, 7), comboLineId('full', b, 7));
  assert.equal(comboLineId('full', a, null), comboLineId('full', a));
  const comboItem = { id: 'full', lineId: 'full::x', quantity: 1, comboSelections: a };
  assert.equal(cartKey(comboItem), 'full::x');
  assert.equal(cartKey({ id: 'gorra' }), 'gorra');
  // a cart saved before the jersey numbers: the old uniform number is dropped, the line's number is sent
  assert.deepEqual(orderLine({ ...comboItem, quantity: 3, jerseyNumber: 0 }), {
    productId: 'full',
    quantity: 1,
    comboSelections: { uniforme: { name: 'Dani' } },
    jerseyNumber: 0,
  });
  assert.equal('jerseyNumber' in orderLine(comboItem), false); // none chosen: the API refuses it
  assert.equal('jerseyNumber' in orderLine({ id: 'gorra', quantity: 1, jerseyNumber: 7 }), false);
  assert.deepEqual(orderLine({ id: 'gorra', quantity: 2, colors: ['Local'], size: 'M' }), {
    productId: 'gorra',
    quantity: 2,
    color: 'Local',
    size: 'M',
  });
});

const FILLED = {
  ...emptySelections(FULL),
  uniforme: { productId: 'unif', size: 'M', color: 'Manga larga', name: 'Dani' },
  chaqueta_saco: { productId: 'saco', size: 'L' },
};
const DATA = { id: 'full', name: 'FULL', price: 100 };
const build = (jerseyNumber, extra = {}) =>
  comboCartLine({
    productId: 'full',
    data: DATA,
    combo: FULL,
    selections: FILLED,
    jerseyNumber,
    ...extra,
  });

test('combo page: the cart line needs the choices and the jersey number', () => {
  assert.deepEqual(build(null), { errorKey: 'label_combo_jersey_required' });
  assert.deepEqual(build(undefined), { errorKey: 'label_combo_jersey_required' });
  assert.deepEqual(build(100), { errorKey: 'label_combo_jersey_required' });
  assert.deepEqual(build(7, { jerseyErrorKey: 'label_jersey_number_unavailable' }), {
    errorKey: 'label_jersey_number_unavailable',
  });
  assert.deepEqual(build(7, { selections: emptySelections(FULL) }), {
    errorKey: 'label_combo_fill_all',
  });
  const { line } = build(7);
  assert.equal(line.jerseyNumber, 7);
  assert.equal(line.quantity, 1);
  assert.equal(line.lineId, comboLineId('full', line.comboSelections, 7));
});

test('cart: changing the number rebuilds the line key; a later add is checked against the new key', () => {
  const seven = build(7).line;
  let cart = [seven, { id: 'gorra', quantity: 1 }];
  const changed = changeLineJerseyNumber(cart, cartKey(seven), 9);
  assert.equal(changed.errorKey, null);
  cart = changed.items;
  assert.equal(cart[0].jerseyNumber, 9);
  assert.equal(cart[0].lineId, comboLineId('full', seven.comboSelections, 9));
  assert.equal(changed.key, cart[0].lineId);
  assert.equal(cart[1].id, 'gorra'); // other lines untouched
  // the same combo with 7 is a new line now; with 9 it is a duplicate
  assert.equal(isLineInCart(cart, build(7).line), false);
  assert.equal(isLineInCart(cart, build(9).line), true);
});

test('cart: a number change that makes the line equal to another is refused', () => {
  const cart = [build(7).line, build(9).line];
  const refused = changeLineJerseyNumber(cart, cartKey(cart[0]), 9);
  assert.equal(refused.errorKey, 'label_jersey_number_duplicate_line');
  assert.equal(refused.items, cart); // unchanged, nothing merged
  assert.equal(refused.key, cartKey(cart[0]));
});

test('cart: an old line without a number (old key) can still get one', () => {
  const old = { id: 'full', lineId: 'full::{}', quantity: 1, comboSelections: {} };
  const { items, key, errorKey } = changeLineJerseyNumber([old], 'full::{}', 3);
  assert.equal(errorKey, null);
  assert.equal(items[0].jerseyNumber, 3);
  assert.equal(key, 'full::{}#3');
  // a simple product never takes one
  const simple = [{ id: 'gorra', quantity: 1 }];
  assert.equal(changeLineJerseyNumber(simple, 'gorra', 3).items, simple);
});

test('order: stored combo choices render like the cart summary', () => {
  const item = {
    combo: [
      {
        itemKey: 'inscripcion',
        itemName: 'Inscripción',
        productName: 'Inscripción 2027',
        values: [],
      },
      {
        itemKey: 'chaqueta_saco',
        itemName: 'Chaqueta o saco',
        productName: 'Saco',
        values: [{ fieldKey: 'size', label: 'Talla', value: 'L' }],
      },
    ],
  };
  assert.deepEqual(orderComboSummary(item)[1], {
    itemName: 'Chaqueta o saco',
    productName: 'Saco',
    values: [{ fieldKey: 'size', label: 'Talla', value: 'L' }],
  });
  assert.deepEqual(orderComboSummary({}), []);
  // with a jersey number on the line the uniform's printed number is shown once, apart
  const uniform = {
    itemName: 'Uniforme',
    values: [
      { fieldKey: 'name', label: 'Nombre', value: 'Dani' },
      { fieldKey: 'number', label: 'Número', value: 7 },
    ],
  };
  assert.deepEqual(
    orderComboSummary({ combo: [uniform], jerseyNumber: 7 })[0].values.map((v) => v.fieldKey),
    ['name']
  );
  assert.deepEqual(
    orderComboSummary({ combo: [uniform] })[0].values.map((v) => v.fieldKey),
    ['name', 'number']
  ); // an order from before the jersey numbers keeps its number
});

test('shop: only published products (drafts stay in Productos)', () => {
  const list = [
    { id: 'a', publish: 'published' },
    { id: 'b', publish: 'draft' },
    { id: 'c' }, // old rows without the field count as published
  ];
  assert.deepEqual(
    publishedOnly(list).map((p) => p.id),
    ['a', 'c']
  );
  assert.deepEqual(publishedOnly(undefined), []);
});

test('admin: adding several products makes one item each; split separates a joined item', () => {
  let editor = comboToEditor(null);
  editor = addProductsAsItems(editor, ['unif', 'medias'], CATALOG);
  assert.deepEqual(
    editor.items.map((i) => [i.name, i.productIds, i.choice]),
    [
      ['Uniforme', ['unif'], false],
      ['Medias y gemeleras', ['medias'], false],
    ]
  );
  // adding one that is already an item does not repeat it
  assert.equal(addProductsAsItems(editor, ['unif'], CATALOG).items.length, 2);

  // a joined item (e.g. saved as "Uniforme o Medias") is split in place, keeping the stored key first
  const joined = {
    ...newEditorItem(['unif', 'medias'], 'Uniforme o Medias'),
    key: 'uniforme_o_medias',
  };
  const split = splitItem(
    { items: [newEditorItem([], 'Inscripción'), joined] },
    joined.localId,
    CATALOG
  );
  assert.deepEqual(
    split.items.map((i) => [i.name, i.productIds, i.key]),
    [
      ['Inscripción', [], ''],
      ['Uniforme', ['unif'], 'uniforme_o_medias'],
      ['Medias y gemeleras', ['medias'], ''],
    ]
  );
});

test('admin: without "the buyer picks" an item keeps a single product', () => {
  const item = { ...newEditorItem(['chaq', 'saco'], 'Chaqueta o saco'), choice: false };
  assert.deepEqual(editorToCombo({ items: [item] }).items[0].productIds, ['chaq']);
  assert.equal(newEditorItem(['chaq', 'saco']).choice, true);
  assert.equal(newEditorItem(['chaq']).choice, false);
});
