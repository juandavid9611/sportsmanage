import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import { getApproveErrorMessage } from './expense-approve-error.js';

const t = (key) => `t:${key}`;

test('a 409 (already approved or rejected meanwhile) gets a translated message', () => {
  const conflict = Object.assign(new Error('Only pending expenses can be approved'), {
    status: 409,
  });
  assert.equal(getApproveErrorMessage(conflict, t), 't:label_expense_already_decided');
});

test('other errors keep their own message, or a generic one', () => {
  const forbidden = Object.assign(new Error('Forbidden'), { status: 403 });
  assert.equal(getApproveErrorMessage(forbidden, t), 'Forbidden');
  assert.equal(getApproveErrorMessage(undefined, t), 't:label_finanzas_load_error');
});
