import test from 'node:test';
import assert from 'node:assert/strict';

/* eslint-disable import/extensions */
import { lineGarments } from './order-supplier-garments.js';
/* eslint-enable import/extensions */

const combo = (values, extra = {}) => ({
  name: 'FULL',
  quantity: 1,
  combo: [
    { itemName: 'Inscripción', values: [] },
    {
      itemName: 'Uniforme',
      productName: 'Uniforme',
      values: [
        { fieldKey: 'size', value: 'M' },
        { fieldKey: 'name', value: 'Dani' },
        ...values,
      ],
    },
    { itemName: 'Chaqueta o saco', values: [{ fieldKey: 'product', value: 'Chaqueta' }] },
    { itemName: 'Medias', productName: 'Medias', values: [{ fieldKey: 'size', value: 'Única' }] },
  ],
  ...extra,
});

test('only the uniform row carries the jersey number', () => {
  const rows = lineGarments(combo([{ fieldKey: 'number', value: 7 }], { jerseyNumber: 7 }));
  assert.deepEqual(
    rows.map((r) => [r.product, r.jerseyName, r.jerseyNumber]),
    [
      ['Uniforme', 'Dani', 7],
      ['Chaqueta', '', ''],
      ['Medias', '', ''],
    ]
  );
});

test('a simple product has no number', () => {
  const [row] = lineGarments({ name: 'Gorra', quantity: 2, size: 'M', jerseyNumber: null });
  assert.equal(row.jerseyNumber, '');
  assert.equal(row.quantity, 2);
});

test('an old order without jerseyNumber keeps its typed uniform number', () => {
  const rows = lineGarments(combo([{ fieldKey: 'number', value: '10' }]));
  assert.equal(rows[0].jerseyNumber, 10);
  assert.equal(rows[1].jerseyNumber, '');
});
