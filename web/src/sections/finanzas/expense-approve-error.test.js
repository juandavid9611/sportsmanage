import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import { getApproveErrorMessage, isNeedsAnotherAdminError } from './expense-approve-error.js';

const t = (key) => `t:${key}`;

test('detects the 409 "Needs another admin" answer of the API', () => {
  const error = Object.assign(new Error('Needs another admin: the requester cannot approve their own expense'), {
    status: 409,
  });
  assert.equal(isNeedsAnotherAdminError(error), true);
  assert.equal(getApproveErrorMessage(error, t), 't:label_expense_needs_other_admin');
});

test('other errors keep their own message', () => {
  const conflict = Object.assign(new Error('Only pending expenses can be approved'), { status: 409 });
  assert.equal(isNeedsAnotherAdminError(conflict), false);
  assert.equal(getApproveErrorMessage(conflict, t), 'Only pending expenses can be approved');
  assert.equal(isNeedsAnotherAdminError(new Error('Needs another admin')), false); // no 409
  assert.equal(isNeedsAnotherAdminError(undefined), false);
});
