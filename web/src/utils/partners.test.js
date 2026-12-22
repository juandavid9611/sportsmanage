/* eslint-disable import/extensions */
import test from 'node:test';
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';

import {
  activeRoleOf,
  PARTNER_TYPES,
  isPartnerUser,
  isPartnerRole,
  userStatusChip,
  linkStatusChip,
  partnerTypeLabel,
  partnerLoginHref,
  invitationShareText,
  invitationStatusChip,
} from './partners.js';

test('only the two partner roles are partner roles', () => {
  assert.equal(isPartnerRole('aliado_comercial'), true);
  assert.equal(isPartnerRole('aliado_salud'), true);
  ['admin', 'coach', 'user', 'team_owner', undefined, null, ''].forEach((role) =>
    assert.equal(isPartnerRole(role), false)
  );
});

test('the active club role wins over the Cognito fallback', () => {
  const user = {
    role: 'user',
    activeAccountId: 'a1',
    accountsRoles: { a1: 'aliado_salud', a2: 'user' },
  };
  assert.equal(activeRoleOf(user), 'aliado_salud');
  assert.equal(isPartnerUser(user), true);
  assert.equal(isPartnerUser({ ...user, activeAccountId: 'a2' }), false);
  assert.equal(activeRoleOf({ role: 'aliado_comercial' }), 'aliado_comercial');
  assert.equal(isPartnerUser(null), false);
});

const es = JSON.parse(readFileSync(new URL('../locales/langs/es/common.json', import.meta.url)));
const en = JSON.parse(readFileSync(new URL('../locales/langs/en/common.json', import.meta.url)));
const fakeT =
  (dict) =>
  (key, vars = {}) =>
    (dict[key] ?? key).replace(/{{(\w+)}}/g, (_, name) => vars[name] ?? '');

test('every label is an i18n key present in es and en', () => {
  const keys = [
    ...PARTNER_TYPES.flatMap((o) => [o.label, o.description]),
    partnerTypeLabel('salud'),
    linkStatusChip('active').label,
    linkStatusChip('disabled').label,
    userStatusChip('active').label,
    userStatusChip('disabled').label,
    invitationStatusChip('pending').label,
    invitationStatusChip('expired').label,
    'partner_invite_share',
    'partner_invite_share_club',
    'partner_portal_title',
    'partner_portal_sign_in_help',
    'partner_nav_home',
  ];
  keys.forEach((key) => {
    assert.ok(es[key], `missing es: ${key}`);
    assert.ok(en[key], `missing en: ${key}`);
  });
  assert.equal(fakeT(es)(partnerTypeLabel('salud')), 'Salud');
  assert.equal(fakeT(es)(linkStatusChip('disabled').label), 'Desactivado');
});

test('the portal login is the regular sign-in, returning to /aliados', () => {
  assert.equal(
    partnerLoginHref('/auth/amplify/sign-in'),
    '/auth/amplify/sign-in?returnTo=%2Faliados&portal=aliados'
  );
});

test('share text names the partner, the club and the link', () => {
  const text = invitationShareText(fakeT(es), {
    partnerName: 'Elite Motion Lab',
    clubName: 'CD Vittoria',
    url: 'https://x/invite/t',
  });
  assert.match(text, /Elite Motion Lab con CD Vittoria/);
  assert.match(text, /https:\/\/x\/invite\/t$/);
});
