import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM necesita la extensión (este archivo corre con `node --test`, no con Vite).
/* eslint-disable import/extensions */
import { getWeekAccess, getSessionAccess } from './training-session-access.js';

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

test('la semana: el autor edita y reabre, el admin revisa lo de otros', () => {
  const can = (status, role, userId, extra) =>
    Object.entries(getWeekAccess({ status, createdBy: 'coach1' }, { role, userId, ...extra }))
      .filter(([, allowed]) => allowed)
      .map(([key]) => key);
  assert.deepEqual(can('draft', 'coach', 'coach1'), ['canEdit']);
  assert.deepEqual(can('rejected', 'coach', 'coach1'), ['canEdit']);
  assert.deepEqual(can('sent', 'coach', 'coach1'), []);
  assert.deepEqual(can('approved', 'coach', 'coach1'), ['canReopen']);
  assert.deepEqual(can('draft', 'coach', 'coach2'), []);
  assert.deepEqual(can('sent', 'admin', 'admin1'), ['canReview']);
  assert.deepEqual(can('sent', 'admin', 'coach1'), ['selfReviewBlocked']);
  assert.deepEqual(can('sent', 'admin', 'coach1', { selfReviewEnabled: true }), ['canReview']);
  assert.deepEqual(can('approved', 'user', 'coach1'), []);
});
