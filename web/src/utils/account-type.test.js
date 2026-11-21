import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import { getAccountType, accountTypeUsesBankAccounts } from './account-type.js';
/* eslint-enable import/extensions */

const userWith = (accountType, extra = {}) => ({
  activeAccountId: 'acc1',
  accounts: { acc1: { settings: accountType === undefined ? {} : { account_type: accountType } }, ...extra },
});

test('a tournament account does not use bank accounts', () => {
  const type = getAccountType(userWith('tournament'));
  assert.equal(type, 'tournament');
  assert.equal(accountTypeUsesBankAccounts(type), false);
});

test('a club account uses bank accounts', () => {
  const type = getAccountType(userWith('club'));
  assert.equal(type, 'club');
  assert.equal(accountTypeUsesBankAccounts(type), true);
});

test('a missing setting, account, or user means club (same default as the API)', () => {
  [userWith(undefined), { activeAccountId: 'x', accounts: {} }, { accounts: {} }, {}, null, undefined].forEach(
    (user) => {
      assert.equal(getAccountType(user), 'club');
      assert.equal(accountTypeUsesBankAccounts(getAccountType(user)), true);
    }
  );
});

test('it reads the ACTIVE account, not the others', () => {
  const user = userWith('club', { acc2: { settings: { account_type: 'tournament' } } });
  assert.equal(getAccountType({ ...user, activeAccountId: 'acc2' }), 'tournament');
  assert.equal(getAccountType(user), 'club');
});
