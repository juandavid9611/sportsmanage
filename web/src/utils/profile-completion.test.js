/* eslint-disable import/extensions */
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  REQUIRED_PROFILE_FIELDS,
  getMissingProfileFields,
  shouldAskProfileCompletion,
} from './profile-completion.js';

const complete = {
  name: 'Alejandra',
  identityCardNumber: '1020',
  phoneNumber: '300',
  address: 'Calle 1',
  rh: 'O+',
  eps: 'Sura',
  emergencyContactName: 'Ana',
  emergencyContactPhoneNumber: '301',
  emergencyContactRelationship: 'Madre',
};

test('a complete profile has nothing missing', () => {
  assert.deepEqual(getMissingProfileFields(complete), []);
});

test('blank, whitespace, null and absent fields count as missing, in form order', () => {
  const user = { ...complete, rh: '  ', eps: null, address: '' };
  delete user.identityCardNumber;
  assert.deepEqual(
    getMissingProfileFields(user).map((f) => f.key),
    ['identityCardNumber', 'address', 'rh', 'eps']
  );
});

test('a user from before these fields existed misses every field but the name', () => {
  assert.equal(getMissingProfileFields({ name: 'X' }).length, REQUIRED_PROFILE_FIELDS.length - 1);
});

test('an unloaded user has nothing missing (no gate while loading)', () => {
  assert.deepEqual(getMissingProfileFields(null), []);
  assert.deepEqual(getMissingProfileFields(undefined), []);
});

test('only players of a club account are asked', () => {
  assert.equal(shouldAskProfileCompletion({ role: 'user', accountType: 'club' }), true);
  assert.equal(shouldAskProfileCompletion({ role: 'admin', accountType: 'club' }), false);
  assert.equal(shouldAskProfileCompletion({ role: 'coach', accountType: 'club' }), false);
  assert.equal(shouldAskProfileCompletion({ role: 'team_owner', accountType: 'club' }), false);
  assert.equal(shouldAskProfileCompletion({ role: 'user', accountType: 'tournament' }), false);
});
