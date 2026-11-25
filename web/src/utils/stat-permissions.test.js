import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import { canEditStats, isForbiddenError } from './stat-permissions.js';
/* eslint-enable import/extensions */

test('admins and coaches can edit stats', () => {
  assert.equal(canEditStats('admin'), true);
  assert.equal(canEditStats('coach'), true);
});

test('players and unknown roles cannot edit stats', () => {
  ['user', 'team_owner', '', null, undefined].forEach((role) => {
    assert.equal(canEditStats(role), false);
  });
});

test('a 403 is recognised, other errors are not', () => {
  assert.equal(isForbiddenError({ response: { status: 403 } }), true);
  assert.equal(isForbiddenError({ status: 403 }), true);
  assert.equal(isForbiddenError({ response: { status: 500 } }), false);
  assert.equal(isForbiddenError(new Error('boom')), false);
  assert.equal(isForbiddenError(null), false);
});
