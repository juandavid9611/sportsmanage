import test from 'node:test';
import assert from 'node:assert/strict';

/* eslint-disable import/extensions */
import { cartSavings, lineSavings, summaryWithSavings } from './checkout-savings.js';
/* eslint-enable import/extensions */

test('a line saves (normal - sale) x quantity; nothing without a sale price', () => {
  assert.equal(lineSavings({ originalPrice: 230000, price: 212000, quantity: 1 }), 18000);
  assert.equal(lineSavings({ originalPrice: 130000, price: 120000, quantity: 2 }), 20000);
  assert.equal(lineSavings({ price: 75000, quantity: 1 }), 0); // old cart lines without originalPrice
  assert.equal(lineSavings({ originalPrice: 75000, price: 75000, quantity: 1 }), 0);
  assert.equal(lineSavings({ originalPrice: 0.3, price: 0.1, quantity: 1 }), 0.2);
});

test('order summary: full subtotal, the offers\' savings and the same total the API charges', () => {
  const items = [
    { originalPrice: 230000, price: 212000, quantity: 1 }, // Combo Base
    { originalPrice: 300000, price: 281000, quantity: 1 }, // Combo Regular
    { price: 75000, quantity: 1 }, // no sale
  ];
  assert.equal(cartSavings(items), 37000);
  assert.deepEqual(summaryWithSavings({ items, subtotal: 568000, shipping: 0 }), {
    subtotal: 605000,
    total: 568000,
    savings: 37000,
  });
  assert.equal(summaryWithSavings({ items: [], subtotal: 1000, shipping: 500 }).total, 1500);
});

test('one combo with a sale price: the summary shows exactly the savings and the total the API charges', () => {
  // Combo Base 230.000 normal, 212.000 sale (the cart the owner opened): there is no order-level discount.
  const items = [{ originalPrice: 230000, price: 212000, quantity: 1 }];
  assert.deepEqual(summaryWithSavings({ items, subtotal: 212000, shipping: 0 }), {
    subtotal: 230000,
    total: 212000,
    savings: 18000,
  });
  // A leftover `discount` is not an input any more: it cannot change the total.
  assert.equal(summaryWithSavings({ items, subtotal: 212000, discount: 5, shipping: 0 }).total, 212000);
});
