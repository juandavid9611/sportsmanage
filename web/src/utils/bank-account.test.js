import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import { isAccountActive } from './bank-account.js';
/* eslint-enable import/extensions */

test('only an explicit is_active=false makes an account inactive', () => {
  assert.equal(isAccountActive({ is_active: true }), true);
  assert.equal(isAccountActive({ is_active: false }), false);
});

test('a legacy account without is_active counts as active, like the API', () => {
  assert.equal(isAccountActive({ id: 'bac_1' }), true);
  assert.equal(isAccountActive({ id: 'bac_1', is_active: null }), true);
});

test('a missing account is not active', () => {
  assert.equal(isAccountActive(null), false);
  assert.equal(isAccountActive(undefined), false);
});
