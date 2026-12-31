/* eslint-disable import/extensions */
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  clubMargin,
  stockLabel,
  monthLabel,
  orderStatus,
  maxOrderQty,
  asPlayerSees,
  whatsappHref,
  nextStatuses,
  needsApproval,
  countByStatus,
  productPayload,
  groupByPartner,
  agreementPrice,
  playerPriceError,
  productFormValues,
  settlementsByMonth,
} from './partner-shop.js';

test('next statuses only move forward', () => {
  assert.deepEqual(
    nextStatuses('preparing').map((s) => s.value),
    ['ready', 'delivered', 'cancelled']
  );
  assert.deepEqual(nextStatuses('delivered'), []);
  assert.equal(orderStatus('raro').label, 'raro');
});

test('agreement price and discount', () => {
  assert.deepEqual(agreementPrice({ price: 200000, priceSale: 170000 }), {
    price: 200000,
    final: 170000,
    discount: 15,
  });
  assert.deepEqual(agreementPrice({ price: 100, priceSale: null }), {
    price: 100,
    final: 100,
    discount: 0,
  });
  assert.equal(agreementPrice({ price: 100, priceSale: 150 }).final, 100);
});

test('stock limits and labels', () => {
  assert.equal(maxOrderQty({ inventoryType: 'unlimited' }), 50);
  assert.equal(maxOrderQty({ available: 3 }), 3);
  assert.equal(maxOrderQty({ available: 900 }), 50);
  assert.equal(stockLabel({ available: 0 }), 'Agotado');
  assert.equal(stockLabel({ available: 1 }), '1 disponible');
  assert.equal(stockLabel({ inventoryType: 'unlimited' }), 'Sin control de stock');
});

test('product form round trip', () => {
  const values = productFormValues({
    name: 'Proteína',
    category: 'Suplementos y nutrición',
    price: 150000,
    priceSale: 120000,
    inventoryType: 'unlimited',
  });
  assert.equal(values.trackStock, false);
  assert.deepEqual(productPayload({ ...values, name: ' Proteína ' }), {
    name: 'Proteína',
    description: null,
    category: 'Suplementos y nutrición',
    price: 150000,
    priceSale: 120000,
    stock: null,
    paused: false,
  });
  assert.equal(productPayload({ ...values, trackStock: true, stock: '4', priceSale: '' }).stock, 4);
  assert.equal(productPayload({ ...values, priceSale: '' }).priceSale, null);
});

test('an edit sends the stock only when it changed, with the value it started from', () => {
  const initial = productFormValues({ name: 'Guayos', price: 10, available: 3 });
  assert.equal('stock' in productPayload({ ...initial, name: 'Guayos 2' }, initial), false);
  const changed = productPayload({ ...initial, stock: '8' }, initial);
  assert.equal(changed.stock, 8);
  assert.equal(changed.stockBase, 3);
  const unlimited = productPayload({ ...initial, trackStock: false }, initial);
  assert.equal(unlimited.stock, null);
  assert.equal(unlimited.stockBase, 3);
  const fromUnlimited = productFormValues({ name: 'Bono', price: 10, inventoryType: 'unlimited' });
  const stocked = productPayload({ ...fromUnlimited, trackStock: true, stock: 5 }, fromUnlimited);
  assert.equal(stocked.stock, 5);
  assert.equal('stockBase' in stocked, false);
});

test('whatsapp link adds the Colombian prefix', () => {
  assert.equal(whatsappHref('300 111 2233'), 'https://wa.me/573001112233');
  assert.equal(whatsappHref('+57 300 111 2233', 'hola'), 'https://wa.me/573001112233?text=hola');
  assert.equal(whatsappHref('123'), null);
});

test('counts per status', () => {
  const counts = countByStatus([
    { status: 'received' },
    { status: 'received' },
    { status: 'cancelled' },
  ]);
  assert.equal(counts.all, 3);
  assert.equal(counts.received, 2);
  assert.equal(counts.delivered, 0);
});

test('shop sections: one per partner with products, in catalog order', () => {
  const partners = [
    { id: 'a', name: 'La Oficina' },
    { id: 'b', name: 'Sin productos' },
    { id: 'c', name: 'Vass Red' },
  ];
  const items = [
    { partnerId: 'c', product: { id: '1' } },
    { partnerId: 'a', product: { id: '2' } },
    { partnerId: 'c', product: { id: '3' } },
  ];
  assert.deepEqual(
    groupByPartner(partners, items).map((g) => [g.partner.name, g.items.map((i) => i.product.id)]),
    [
      ['La Oficina', ['2']],
      ['Vass Red', ['1', '3']],
    ]
  );
  assert.deepEqual(groupByPartner(partners, []), []);
});

test('a new product starts without a category', () => {
  assert.equal(productFormValues(null).category, '');
  assert.equal(productFormValues({ category: 'Servicios' }).category, 'Servicios');
});

test('club price, player price and the margin of the club', () => {
  const whey = { price: 200000, clubPrice: 175000, playerPrice: null };
  assert.equal(needsApproval(whey), true);
  assert.equal(clubMargin(whey, 180000), 5000);
  assert.equal(playerPriceError(whey, 180000), null);
  assert.equal(playerPriceError(whey, 175000), null);
  assert.match(playerPriceError(whey, 174999), /menor/);
  assert.match(playerPriceError(whey, 200001), /mayor/);
  assert.match(playerPriceError(whey, ''), /Escribe/);
  const approved = { ...whey, playerPrice: 180000 };
  assert.equal(needsApproval(approved), false);
  assert.equal(agreementPrice(asPlayerSees(approved)).final, 180000);
  assert.equal(agreementPrice(asPlayerSees(whey)).final, 200000);
});

test('accounts by month, newest first', () => {
  const rows = [
    { month: '2026-11', clubEarnings: 1000 },
    { month: '2026-12', clubEarnings: 60000 },
    { month: '2026-12', clubEarnings: 0 },
  ];
  assert.deepEqual(
    settlementsByMonth(rows).map((m) => [m.month, m.rows.length, m.total]),
    [
      ['2026-12', 2, 60000],
      ['2026-11', 1, 1000],
    ]
  );
  assert.match(monthLabel('2026-12'), /^Diciembre.*2026$/);
});
