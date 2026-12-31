import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM necesita la extensión (este archivo corre con `node --test`, no con Vite).
/* eslint-disable import/extensions */
import { getSessionAccess } from './training-session-access.js';

const session = (status, createdBy = 'coach1') => ({ status, createdBy });

test('solo el autor edita, y solo borradores o sesiones con ajustes', () => {
  assert.equal(getSessionAccess(session('draft'), { role: 'coach', userId: 'coach1' }).canEdit, true);
  assert.equal(getSessionAccess(session('rejected'), { role: 'coach', userId: 'coach1' }).canEdit, true);
  assert.equal(getSessionAccess(session('sent'), { role: 'coach', userId: 'coach1' }).canEdit, false);
  assert.equal(getSessionAccess(session('draft'), { role: 'admin', userId: 'admin1' }).canEdit, false);
  assert.equal(getSessionAccess(session('draft', ''), { role: 'coach', userId: 'coach2' }).canEdit, true);
  assert.equal(getSessionAccess(session('draft'), { role: 'user', userId: 'coach1' }).canEdit, false);
});

test('nadie revisa lo suyo, salvo que el club lo permita', () => {
  const own = session('sent', 'admin1');
  const blocked = getSessionAccess(own, { role: 'admin', userId: 'admin1' });
  assert.deepEqual([blocked.canReview, blocked.selfReviewBlocked], [false, true]);
  const allowed = getSessionAccess(own, { role: 'admin', userId: 'admin1', selfReviewEnabled: true });
  assert.deepEqual([allowed.canReview, allowed.selfReviewBlocked], [true, false]);
  assert.equal(getSessionAccess(own, { role: 'admin', userId: 'admin2' }).canReview, true);
  assert.equal(getSessionAccess(own, { role: 'coach', userId: 'coach1' }).canReview, false);
});

test('una sesión de una semana se edita, pero no se envía, revisa ni reasigna suelta', () => {
  const inWeek = (status) => ({ ...session(status), microcycleId: 'w' });
  const author = getSessionAccess(inWeek('draft'), { role: 'coach', userId: 'coach1' });
  assert.deepEqual([author.canEdit, author.canSend], [true, false]);
  assert.equal(getSessionAccess(session('draft'), { role: 'coach', userId: 'coach1' }).canSend, true);
  assert.equal(getSessionAccess(inWeek('sent'), { role: 'admin', userId: 'a' }).canReview, false);
  assert.equal(getSessionAccess(inWeek('draft'), { role: 'admin', userId: 'a' }).canReassign, false);
});

test('solo el admin reasigna, y no mientras está en revisión o aprobada', () => {
  assert.equal(getSessionAccess(session('draft'), { role: 'admin', userId: 'a' }).canReassign, true);
  assert.equal(getSessionAccess(session('draft'), { role: 'coach', userId: 'coach1' }).canReassign, false);
  assert.equal(getSessionAccess(session('sent'), { role: 'admin', userId: 'a' }).canReassign, false);
  assert.equal(getSessionAccess(session('approved'), { role: 'admin', userId: 'a' }).canReassign, false);
});

test('sin sesión cargada no se puede nada', () => {
  const access = getSessionAccess(null, { role: 'admin', userId: 'a' });
  assert.ok(Object.values(access).every((allowed) => allowed === false));
});
