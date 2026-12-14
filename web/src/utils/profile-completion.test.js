/* eslint-disable import/extensions */
import test from 'node:test';
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';

import {
  saveProfile,
  isPlayerOnly,
  profileNoticeKind,
  isProfileEditPath,
  buildProfileUpdate,
  isBlankProfileValue,
  DEFAULT_SHIRT_NUMBER,
  REQUIRED_PROFILE_FIELDS,
  getMissingProfileFields,
  isProfileCompletionAsked,
  shouldAskProfileCompletion,
} from './profile-completion.js';

const locale = (lang) =>
  JSON.parse(
    readFileSync(new URL(`../locales/langs/${lang}/common.json`, import.meta.url), 'utf8')
  );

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

test('every required field has its label and its required error in Spanish and English', () => {
  ['es', 'en'].forEach((lang) => {
    const strings = locale(lang);
    REQUIRED_PROFILE_FIELDS.forEach(({ key, labelKey, requiredKey }) => {
      assert.ok(strings[labelKey], `${lang}: ${key} has no label (${labelKey})`);
      assert.ok(strings[requiredKey], `${lang}: ${key} has no required error (${requiredKey})`);
    });
    [
      'label_profile_incomplete_own',
      'label_profile_incomplete_admin',
      'label_profile_incomplete_self',
    ]
      .concat(['label_profile_na_hint', 'label_profile_gate_title', 'label_profile_gate_body'])
      .forEach((key) => assert.ok(strings[key], `${lang}: missing ${key}`));
  });
});

test('required keys are unique, so the form schema built from them has one rule per field', () => {
  const keys = REQUIRED_PROFILE_FIELDS.map((f) => f.key);
  assert.equal(new Set(keys).size, keys.length);
});

test('blank means what the form rejects (trimmed empty text); numbers like 0 and "N/A" are filled', () => {
  [null, undefined, '', '   ', '\t\n'].forEach((v) =>
    assert.equal(isBlankProfileValue(v), true, String(v))
  );
  [0, '0', 7, 'N/A', ' x '].forEach((v) => assert.equal(isBlankProfileValue(v), false, String(v)));
  assert.deepEqual(getMissingProfileFields({ ...complete, identityCardNumber: 0, eps: 'N/A' }), []);
});

const club = 'club';
const ws = (...roles) => roles.map((role, i) => ({ id: `w${i}`, role }));

test('a player is `user` in every membership of the account', () => {
  assert.equal(isPlayerOnly({ accountRole: 'user', workspaces: ws('user') }), true);
  assert.equal(isPlayerOnly({ accountRole: 'user', workspaces: ws('user', 'user') }), true);
});

test('coach or admin in any category is not a player, even if the account role says user', () => {
  // accountsRoles keeps only the last membership, so it can say `user` for a coach of another category.
  assert.equal(isPlayerOnly({ accountRole: 'user', workspaces: ws('user', 'coach') }), false);
  assert.equal(isPlayerOnly({ accountRole: 'user', workspaces: ws('admin', 'user') }), false);
  assert.equal(isPlayerOnly({ accountRole: 'admin', workspaces: ws('user') }), false);
});

test('missing or unloaded roles never block (fails open)', () => {
  assert.equal(isPlayerOnly({ accountRole: 'user', workspaces: [] }), false);
  assert.equal(isPlayerOnly({ accountRole: 'user', workspaces: undefined }), false);
  assert.equal(isPlayerOnly({ accountRole: undefined, workspaces: ws(undefined) }), false);
  assert.equal(isPlayerOnly({ accountRole: null, workspaces: ws(null) }), false);
  // An account role that did not load does not hide the categories' roles.
  assert.equal(isPlayerOnly({ accountRole: undefined, workspaces: ws('user') }), true);
});

test('only players of a club account are asked', () => {
  const player = { accountRole: 'user', workspaces: ws('user') };
  assert.equal(shouldAskProfileCompletion({ ...player, accountType: club }), true);
  assert.equal(shouldAskProfileCompletion({ ...player, accountType: 'tournament' }), false);
  assert.equal(shouldAskProfileCompletion({ ...player, accountType: undefined }), false);
  ['admin', 'coach', 'team_owner'].forEach((role) =>
    assert.equal(
      shouldAskProfileCompletion({ accountRole: role, workspaces: ws(role), accountType: club }),
      false,
      role
    )
  );
});

test('the gate stays off the profile edit page, with or without a query string', () => {
  const edit = '/dashboard/user/abc/own-edit';
  assert.equal(isProfileEditPath(edit, edit), true);
  assert.equal(isProfileEditPath(`${edit}?tab=1`, edit), true);
  assert.equal(isProfileEditPath('/dashboard', edit), false);
  assert.equal(isProfileEditPath(undefined, edit), false);
});

test('the form says "to keep using the app" only to the blocked player; tournament accounts get nothing', () => {
  const base = { missingCount: 2, accountType: club };
  assert.equal(profileNoticeKind({ ...base, ownEditBlocked: true }), 'blocking');
  assert.equal(profileNoticeKind({ ...base, ownEditBlocked: false }), 'neutral');
  assert.equal(
    profileNoticeKind({ ...base, accountType: 'tournament', ownEditBlocked: true }),
    null
  );
  assert.equal(profileNoticeKind({ ...base, missingCount: 0, ownEditBlocked: true }), null);
});

test('the gate hook reads the active account role and the categories, and waits for the user', () => {
  const user = { id: 'u1', activeAccountId: 'a1', accountsRoles: { a1: 'user', a2: 'admin' } };
  assert.equal(isProfileCompletionAsked({ user, accountType: club, workspaces: ws('user') }), true);
  // Admin in another account does not matter; coach in one category of this account does.
  assert.equal(
    isProfileCompletionAsked({
      user,
      accountType: club,
      workspaces: [...ws('user'), ...ws('coach')],
    }),
    false
  );
  assert.equal(
    isProfileCompletionAsked({
      user: { ...user, activeAccountId: 'a2' },
      accountType: club,
      workspaces: ws('user'),
    }),
    false
  );
  assert.equal(
    isProfileCompletionAsked({ user: null, accountType: club, workspaces: ws('user') }),
    false
  );
  assert.equal(
    isProfileCompletionAsked({
      user: { ...user, id: '' },
      accountType: club,
      workspaces: ws('user'),
    }),
    false
  );
  assert.equal(isProfileCompletionAsked({ user, accountType: club, workspaces: [] }), false);
});

test('a player who never had a shirt number does not save the default "0"', () => {
  const data = { email: 'Ana@Example.com', name: 'Ana', shirtNumber: DEFAULT_SHIRT_NUMBER };
  ['', null, undefined].forEach((stored) => {
    const update = buildProfileUpdate(data, { status: 'active', shirtNumber: stored });
    assert.equal('shirtNumber' in update, false, String(stored));
    assert.equal(update.email, 'ana@example.com');
    assert.equal(update.status, 'active');
  });
  // A typed number, or one the profile already had (0 included), is sent.
  assert.equal(
    buildProfileUpdate({ ...data, shirtNumber: '10' }, { status: 'active', shirtNumber: '' })
      .shirtNumber,
    '10'
  );
  assert.equal(buildProfileUpdate(data, { status: 'active', shirtNumber: '0' }).shirtNumber, '0');
  assert.equal(buildProfileUpdate(data, { status: 'active', shirtNumber: 0 }).shirtNumber, '0');
  // The form data is not mutated.
  assert.equal(data.email, 'Ana@Example.com');
});

test('saving waits for the profile cache before resolving, so the gate never reads the old profile', async () => {
  const calls = [];
  let revalidated = false;
  await saveProfile({
    userId: 'u1',
    update: { name: 'Ana' },
    updateUser: async (id, body) => calls.push(['update', id, body]),
    revalidateUser: async (id) => {
      await new Promise((resolve) => setTimeout(resolve, 5));
      revalidated = true;
      calls.push(['revalidate', id]);
    },
  });
  assert.equal(revalidated, true);
  assert.deepEqual(calls, [
    ['update', 'u1', { name: 'Ana' }],
    ['revalidate', 'u1'],
  ]);

  // A failed save does not refresh the cache and reaches the form's error toast.
  let revalidatedAfterError = false;
  await assert.rejects(
    saveProfile({
      userId: 'u1',
      update: {},
      updateUser: async () => {
        throw new Error('boom');
      },
      revalidateUser: async () => {
        revalidatedAfterError = true;
      },
    }),
    /boom/
  );
  assert.equal(revalidatedAfterError, false);
});
