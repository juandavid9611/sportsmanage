/* eslint-disable import/extensions */
import test from 'node:test';
import assert from 'node:assert/strict';

import { ORDER_PAYMENT_TABS, getOrderPaymentStatus } from './order-payment-status.js';

test('the charge status wins over the order status', () => {
  assert.equal(getOrderPaymentStatus({ status: 'pending', paymentStatus: 'partial' }), 'partial');
  assert.equal(getOrderPaymentStatus({ status: 'pending', paymentStatus: 'overdue' }), 'overdue');
});

test('a cancelled or refunded order shows as such, whatever its charge says', () => {
  assert.equal(getOrderPaymentStatus({ status: 'cancelled', paymentStatus: 'canceled' }), 'cancelled');
  assert.equal(getOrderPaymentStatus({ status: 'cancelled', paymentStatus: 'pending' }), 'cancelled');
  assert.equal(getOrderPaymentStatus({ status: 'refunded', paymentStatus: 'paid' }), 'refunded');
});

test('the API spelling `canceled` is shown with the locale key `cancelled`', () => {
  assert.equal(getOrderPaymentStatus({ status: 'pending', paymentStatus: 'canceled' }), 'cancelled');
});

test('orders without a charge fall back to the order status', () => {
  assert.equal(getOrderPaymentStatus({ status: 'completed' }), 'paid');
  assert.equal(getOrderPaymentStatus({ status: 'paid' }), 'paid');
  assert.equal(getOrderPaymentStatus({ status: 'pending' }), 'pending');
});

test('every status an order can show has a tab, so no order is reachable only from "all"', () => {
  const tabs = ORDER_PAYMENT_TABS.map((tab) => tab.value);
  [
    { status: 'cancelled' },
    { status: 'refunded' },
    { status: 'pending', paymentStatus: 'approval_pending' },
    { status: 'pending', paymentStatus: 'canceled' },
  ].forEach((order) => assert.ok(tabs.includes(getOrderPaymentStatus(order))));
});
