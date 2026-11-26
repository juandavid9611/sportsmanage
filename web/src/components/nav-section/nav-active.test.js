import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import { paths } from '../../routes/paths.js';
import { pathMatches, isChildPathActive } from './nav-active.js';
import { buildClubAreaNav, AREA_NAV_ICON_KEYS } from '../../layouts/nav-areas.js';
import { buildLegacyNav, LEGACY_NAV_ICON_KEYS } from '../../layouts/nav-legacy.js';
/* eslint-enable import/extensions */

const t = (key) => key;
const iconsOf = (keys) => Object.fromEntries(keys.map((key) => [key, key]));
const parents = (groups) =>
  groups.flatMap((group) => group.items).filter((item) => item.children?.length);

const areaParent = (key) =>
  parents(buildClubAreaNav({ t, paths, icons: iconsOf(AREA_NAV_ICON_KEYS) })).find(
    (item) => item.key === key
  );

test('Entrenamiento is active on each child page and the pages below them', () => {
  const training = areaParent('training');
  [
    '/dashboard/attendance',
    '/dashboard/attendance/votation/new',
    '/dashboard/training-sessions',
    '/dashboard/training-sessions/',
    '/dashboard/training-sessions/abc',
    '/dashboard/training-sessions/abc/edit',
  ].forEach((pathname) => assert.equal(isChildPathActive(training.children, pathname), true, pathname));
});

test('Entrenamiento is not active elsewhere', () => {
  const training = areaParent('training');
  ['/dashboard', '/dashboard/votaciones', '/dashboard/attendance-report', '/dashboard/deportiva'].forEach(
    (pathname) => assert.equal(isChildPathActive(training.children, pathname), false, pathname)
  );
});

test('every parent of both trees is active on each of its child paths', () => {
  [
    ...parents(buildClubAreaNav({ t, paths, icons: iconsOf(AREA_NAV_ICON_KEYS) })),
    ...parents(buildLegacyNav({ t, paths, icons: iconsOf(LEGACY_NAV_ICON_KEYS) })),
  ].forEach((parent) =>
    parent.children.forEach((child) =>
      assert.equal(isChildPathActive(parent.children, child.path), true, `${parent.title} ${child.path}`)
    )
  );
});

test('legacy nav: children already share the parent prefix, so the active state does not change', () => {
  parents(buildLegacyNav({ t, paths, icons: iconsOf(LEGACY_NAV_ICON_KEYS) })).forEach((parent) =>
    parent.children.forEach((child) => assert.ok(child.path.includes(parent.path), child.path))
  );
});

test('pathMatches: segment boundary, query and trailing slash ignored, external and # never match', () => {
  assert.equal(pathMatches('/dashboard/user', '/dashboard/user'), true);
  assert.equal(pathMatches('/dashboard/user', '/dashboard/user/1/edit'), true);
  assert.equal(pathMatches('/dashboard/user', '/dashboard/users'), false);
  assert.equal(pathMatches('/dashboard/user?x=1', '/dashboard/user/'), true);
  assert.equal(pathMatches('https://example.com', 'https://example.com'), false);
  assert.equal(pathMatches('#', '#'), false);
  assert.equal(pathMatches(undefined, '/dashboard'), false);
  assert.equal(isChildPathActive(undefined, '/dashboard'), false);
});
