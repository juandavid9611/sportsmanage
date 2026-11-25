import test from 'node:test';
import assert from 'node:assert/strict';

/* eslint-disable import/extensions */
import {
  isCombo,
  cartKey,
  slugKey,
  orderLine,
  comboLineId,
  parseOptions,
  newEditorItem,
  DEFAULT_SIZES,
  editorToCombo,
  fillableItems,
  comboToEditor,
  emptySelections,
  apiItemToEditor,
  selectionErrors,
  comboEditorError,
  selectionSummary,
  selectionsPayload,
  orderComboSummary,
} from './combo-logic.js';
/* eslint-enable import/extensions */

function fullEditor() {
  const inscripcion = { ...newEditorItem('included'), name: 'Inscripción' };
  const uniforme = { ...newEditorItem('uniform'), name: 'Uniforme', sizes: ['S', 'M', 'L'] };
  const medias = { ...newEditorItem('garment'), name: 'Medias y gemeleras', sizes: ['Única'] };
  const chaqueta = { ...newEditorItem('choice'), name: 'Chaqueta o saco' };
  return {
    items: [inscripcion, uniforme, medias, chaqueta],
    allowInstallments: true,
    maxInstallments: 3,
    paymentDueDate: '2027-01-31',
  };
}

test('parseOptions trims, drops empties and repeats', () => {
  assert.deepEqual(parseOptions(' S, M ,,L, M '), ['S', 'M', 'L']);
  assert.deepEqual(parseOptions(''), []);
});

test('slugKey makes stable, unique keys', () => {
  assert.equal(slugKey('Chaqueta o saco'), 'chaqueta_o_saco');
  assert.equal(slugKey('Inscripción'), 'inscripcion');
  assert.equal(slugKey('Uniforme', ['uniforme']), 'uniforme_2');
  assert.equal(slugKey('!!!'), 'item');
});

test('editor -> API combo (the FULL combo of the image)', () => {
  const combo = editorToCombo(fullEditor());
  assert.deepEqual(
    combo.items.map((i) => i.key),
    ['inscripcion', 'uniforme', 'medias_y_gemeleras', 'chaqueta_o_saco']
  );
  assert.deepEqual(combo.items[0].fields, []);
  assert.deepEqual(
    combo.items[1].fields.map((f) => [f.key, f.type]),
    [
      ['talla_camiseta', 'size'],
      ['talla_pantaloneta', 'size'],
      ['nombre', 'text'],
      ['numero', 'number'],
    ]
  );
  assert.deepEqual(combo.items[1].fields[0].options, ['S', 'M', 'L']);
  assert.deepEqual(combo.items[3].fields[0], {
    key: 'prenda',
    label: 'Prenda',
    type: 'choice',
    options: ['Chaqueta', 'Saco'],
  });
  assert.equal(combo.allowInstallments, true);
  assert.equal(combo.maxInstallments, 3);
  assert.equal(combo.paymentDueDate, '2027-01-31');
  assert.equal(editorToCombo({ ...fullEditor(), allowInstallments: false }).maxInstallments, null);
});

test('API combo -> editor round trip keeps keys and types', () => {
  const combo = editorToCombo(fullEditor());
  const editor = comboToEditor(combo);
  assert.deepEqual(
    editor.items.map((i) => i.type),
    ['included', 'uniform', 'garment', 'choice']
  );
  assert.equal(editor.items[1].key, 'uniforme');
  assert.deepEqual(editorToCombo(editor).items, combo.items);
  // unknown shapes are kept as they are
  const custom = {
    key: 'x',
    name: 'X',
    fields: [{ key: 'a', label: 'A', type: 'text', maxLength: 5 }],
  };
  assert.equal(apiItemToEditor(custom).type, 'custom');
  assert.deepEqual(editorToCombo({ items: [apiItemToEditor(custom)] }).items[0], custom);
  assert.deepEqual(comboToEditor(null).items, []);
});

test('editor validation', () => {
  assert.equal(comboEditorError(fullEditor()), null);
  assert.equal(comboEditorError({ items: [] }).key, 'label_combo_error_no_items');
  const noName = fullEditor();
  noName.items[1].name = ' ';
  assert.equal(comboEditorError(noName).key, 'label_combo_error_item_name');
  const repeated = fullEditor();
  repeated.items[2].name = 'uniforme';
  assert.equal(comboEditorError(repeated).key, 'label_combo_error_item_repeated');
  const noSizes = fullEditor();
  noSizes.items[2].sizes = [];
  assert.equal(comboEditorError(noSizes).key, 'label_combo_error_sizes');
  const oneChoice = fullEditor();
  oneChoice.items[3].choices = ['Chaqueta'];
  assert.equal(comboEditorError(oneChoice).key, 'label_combo_error_choices');
  const badRange = fullEditor();
  badRange.items[1].numberMin = 50;
  badRange.items[1].numberMax = 10;
  assert.equal(comboEditorError(badRange).key, 'label_combo_error_number_range');
  assert.equal(
    comboEditorError({ ...fullEditor(), maxInstallments: 1 }).key,
    'label_combo_error_installments'
  );
  assert.equal(newEditorItem().sizes.length, DEFAULT_SIZES.length);
});

const PRODUCT = { id: 'full', combo: editorToCombo(fullEditor()) };

test('buyer: empty selections preselect single options and validate like the API', () => {
  assert.equal(isCombo(PRODUCT), true);
  assert.equal(isCombo({ id: 'gorra', combo: null }), false);
  assert.deepEqual(
    fillableItems(PRODUCT.combo).map((i) => i.key),
    ['uniforme', 'medias_y_gemeleras', 'chaqueta_o_saco']
  );
  const empty = emptySelections(PRODUCT.combo);
  assert.equal(empty.medias_y_gemeleras.talla, 'Única');
  assert.equal(empty.uniforme.talla_camiseta, '');
  const errors = selectionErrors(PRODUCT.combo, empty);
  assert.equal(errors['uniforme.talla_camiseta'], 'label_combo_field_required');
  assert.equal(errors['medias_y_gemeleras.talla'], undefined);

  const filled = {
    ...empty,
    uniforme: { talla_camiseta: 'M', talla_pantaloneta: 'L', nombre: ' Dani ', numero: '10' },
    chaqueta_o_saco: { prenda: 'Saco', talla: 'XL' },
  };
  assert.deepEqual(selectionErrors(PRODUCT.combo, filled), {});
  assert.equal(
    selectionErrors(PRODUCT.combo, { ...filled, uniforme: { ...filled.uniforme, numero: '100' } })[
      'uniforme.numero'
    ],
    'label_combo_field_range'
  );
  assert.equal(
    selectionErrors(PRODUCT.combo, {
      ...filled,
      uniforme: { ...filled.uniforme, nombre: 'X'.repeat(13) },
    })['uniforme.nombre'],
    'label_combo_field_too_long'
  );
  const payload = selectionsPayload(PRODUCT.combo, filled);
  assert.equal(payload.uniforme.nombre, 'Dani');
  assert.equal(payload.uniforme.numero, 10);

  const summary = selectionSummary(PRODUCT.combo, payload);
  assert.equal(summary.length, 4);
  assert.deepEqual(summary[0], { itemName: 'Inscripción', values: [] });
  assert.deepEqual(summary[3].values[0], { label: 'Prenda', value: 'Saco' });
});

test('cart: each combo is its own line; order lines carry the selections', () => {
  const a = { uniforme: { numero: 10, nombre: 'Dani' } };
  const b = { uniforme: { nombre: 'Dani', numero: 10 } };
  assert.equal(comboLineId('full', a), comboLineId('full', b)); // key order does not matter
  assert.notEqual(comboLineId('full', a), comboLineId('full', { uniforme: { numero: 7 } }));
  const comboItem = { id: 'full', lineId: 'full::x', quantity: 1, comboSelections: a };
  assert.equal(cartKey(comboItem), 'full::x');
  assert.equal(cartKey({ id: 'gorra' }), 'gorra');
  assert.deepEqual(orderLine({ ...comboItem, quantity: 3 }), {
    productId: 'full',
    quantity: 1,
    comboSelections: a,
  });
  assert.deepEqual(orderLine({ id: 'gorra', quantity: 2, colors: ['Local'], size: 'M' }), {
    productId: 'gorra',
    quantity: 2,
    color: 'Local',
    size: 'M',
  });
});

test('order: stored combo selections render like the cart summary', () => {
  const item = {
    combo: [
      { itemKey: 'inscripcion', itemName: 'Inscripción', values: [] },
      {
        itemKey: 'uniforme',
        itemName: 'Uniforme',
        values: [{ fieldKey: 'numero', label: 'Número', value: 10 }],
      },
    ],
  };
  assert.deepEqual(orderComboSummary(item), [
    { itemName: 'Inscripción', values: [] },
    { itemName: 'Uniforme', values: [{ label: 'Número', value: 10 }] },
  ]);
  assert.deepEqual(orderComboSummary({}), []);
});
