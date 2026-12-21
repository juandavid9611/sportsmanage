/* eslint-disable import/extensions */
import test from 'node:test';
import assert from 'node:assert/strict';

import {
  activeRoleOf,
  isPartnerUser,
  isPartnerRole,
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

test('labels in Spanish', () => {
  assert.equal(partnerTypeLabel('salud'), 'Salud');
  assert.equal(partnerTypeLabel('comercial'), 'Comercial');
  assert.equal(linkStatusChip('active').label, 'Activo');
  assert.equal(linkStatusChip('disabled').label, 'Desactivado');
  assert.equal(invitationStatusChip('pending').label, 'Pendiente');
  assert.equal(invitationStatusChip('expired').label, 'Vencida');
});

test('the portal login is the regular sign-in, returning to /aliados', () => {
  assert.equal(
    partnerLoginHref('/auth/amplify/sign-in'),
    '/auth/amplify/sign-in?returnTo=%2Faliados&portal=aliados'
  );
});

test('share text names the partner, the club and the link', () => {
  const text = invitationShareText({
    partnerName: 'Elite Motion Lab',
    clubName: 'CD Vittoria',
    url: 'https://x/invite/t',
  });
  assert.match(text, /Elite Motion Lab con CD Vittoria/);
  assert.match(text, /https:\/\/x\/invite\/t$/);
});
