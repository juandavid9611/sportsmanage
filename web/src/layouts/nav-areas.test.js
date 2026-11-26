import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import { paths } from '../routes/paths.js';
import { filterNavByAccountType } from './nav-filter.js';
import { buildLegacyNav, LEGACY_NAV_ICON_KEYS } from './nav-legacy.js';
import {
  filterClubNav,
  buildClubAreaNav,
  isAreaNavEnabled,
  COMPETENCIA_LINKS,
  AREA_NAV_ICON_KEYS,
} from './nav-areas.js';
/* eslint-enable import/extensions */

const t = (key) => key;
const icons = Object.fromEntries(AREA_NAV_ICON_KEYS.map((key) => [key, `icon:${key}`]));
const build = () => buildClubAreaNav({ t, paths, icons });

const flatten = (items) =>
  items.flatMap((item) => [item, ...(item.children ? flatten(item.children) : [])]);
const allItems = (groups) => groups.flatMap((group) => flatten(group.items));
const allPaths = (groups) => new Set(allItems(groups).map((item) => item.path));

// Every path of today's club nav (flag off, finance admin: every item visible), from the REAL legacy
// builder, minus the two items that moved to the Competencia hub.
const legacyClubPaths = () =>
  allPaths(
    filterNavByAccountType(
      buildLegacyNav({
        t,
        paths,
        icons: Object.fromEntries(LEGACY_NAV_ICON_KEYS.map((key) => [key, key])),
      }),
      'club',
      true
    )
  );
const HUB_PATHS = Object.values(COMPETENCIA_LINKS);
const OLD_CLUB_PATHS = [...legacyClubPaths()].filter((path) => !HUB_PATHS.includes(path));

const NEW_PATHS = [
  '/dashboard/deportiva',
  '/dashboard/deportiva/competencia',
  '/dashboard/administrativa',
  '/dashboard/financiera',
];

const PLAYER = { role: 'user', isFinanceAdmin: false };
const COGNITO_ADMIN = { role: 'admin', isFinanceAdmin: false };
const FULL_ADMIN = { role: 'admin', isFinanceAdmin: true };
const WORKSPACE_ADMIN = { role: 'user', isFinanceAdmin: true };

const FINANCE_ADMIN_PATHS = [
  '/dashboard/finanzas',
  '/dashboard/finanzas/accounts',
  '/dashboard/finanzas/budget',
  '/dashboard/finanzas/torneos',
  '/dashboard/finanzas/summary',
];

test('the area tree holds every path of the old club nav plus the four new ones', () => {
  assert.ok(OLD_CLUB_PATHS.length >= 20, `only ${OLD_CLUB_PATHS.length} legacy paths`);
  HUB_PATHS.forEach((path) => assert.ok(legacyClubPaths().has(path), `hub link ${path} not in legacy nav`));
  const found = allPaths(build());
  [...OLD_CLUB_PATHS, ...NEW_PATHS].forEach((path) => {
    assert.ok(found.has(path), `missing ${path}`);
  });
});

test('the new area paths are the ones of routes/paths.js', () => {
  assert.deepEqual(paths.dashboard.areas, {
    sports: '/dashboard/deportiva',
    competition: '/dashboard/deportiva/competencia',
    admin: '/dashboard/administrativa',
    finance: '/dashboard/financiera',
  });
});

test('"Partidos" and "Torneos del Club" leave the sidebar but stay reachable from the hub', () => {
  const found = allPaths(build());
  assert.equal(found.has('/dashboard/events'), false);
  assert.equal(found.has('/dashboard/club-tournaments'), false);
  assert.equal(COMPETENCIA_LINKS.matches, '/dashboard/events');
  assert.equal(COMPETENCIA_LINKS.tournaments, '/dashboard/club-tournaments');
  assert.ok(found.has(paths.dashboard.areas.competition));
});

test('groups come in the owner order and the first item of each area is its panel', () => {
  const groups = build();
  assert.deepEqual(
    groups.map((group) => group.key),
    ['top', 'sports', 'admin', 'finance', 'more']
  );
  assert.equal(groups[0].subheader, 'SportsManage 9.0.1');
  assert.deepEqual(
    groups.slice(1).map((group) => group.subheader),
    ['nav_area_sports', 'nav_area_admin', 'nav_area_finance', 'nav_more']
  );
  assert.equal(groups[1].items[0].path, '/dashboard/deportiva');
  assert.equal(groups[2].items[0].path, '/dashboard/administrativa');
  assert.equal(groups[3].items[0].path, '/dashboard/financiera');
});

test('Entrenamiento is a parent with Asistencia and Sesiones de entrenamiento', () => {
  const training = allItems(build()).find((item) => item.key === 'training');
  assert.deepEqual(
    training.children.map((child) => [child.title, child.path]),
    [
      ['nav_attendance', '/dashboard/attendance'],
      ['label_training_sessions', '/dashboard/training-sessions'],
    ]
  );
});

test('keys are unique and every top-level item has an icon', () => {
  const groups = build();
  const keys = allItems(groups).map((item) => item.key);
  assert.equal(new Set(keys).size, keys.length);
  assert.ok(keys.every(Boolean));
  groups.forEach((group) =>
    group.items.forEach((item) => assert.ok(item.icon, `no icon on ${item.key}`))
  );
});

test('a player sees no admin item, no administrative group and no finance admin items', () => {
  const groups = filterClubNav(build(), PLAYER);
  assert.equal(
    groups.some((group) => group.key === 'admin'),
    false
  );
  const items = allItems(groups);
  assert.equal(
    items.some((item) => item.roles && !item.roles.includes('user')),
    false
  );
  assert.equal(
    items.some((item) => item.financeAdmin),
    false
  );
  const finance = groups.find((group) => group.key === 'finance');
  assert.deepEqual(
    finance.items.map((item) => item.path),
    ['/dashboard/financiera', '/dashboard/invoice/user-list']
  );
  const sports = groups.find((group) => group.key === 'sports');
  assert.equal(sports.items.length, 4);
  assert.equal(flatten(sports.items).length, 6);
});

test('a finance admin sees the five finance items, flat in the finance area', () => {
  [FULL_ADMIN, WORKSPACE_ADMIN].forEach((ctx) => {
    const finance = filterClubNav(build(), ctx).find((group) => group.key === 'finance');
    const financePaths = finance.items.map((item) => item.path);
    FINANCE_ADMIN_PATHS.forEach((path) => assert.ok(financePaths.includes(path), path));
    assert.ok(finance.items.every((item) => !item.children));
  });
});

test('a workspace admin who is not a Cognito admin gets no Pagos totales and no administrative area', () => {
  const groups = filterClubNav(build(), WORKSPACE_ADMIN);
  assert.equal(
    groups.some((group) => group.key === 'admin'),
    false
  );
  assert.equal(allPaths(groups).has('/dashboard/invoice'), false);
});

test('a Cognito admin without finance sees Pagos totales but no Gastos', () => {
  const groups = filterClubNav(build(), COGNITO_ADMIN);
  const found = allPaths(groups);
  assert.ok(found.has('/dashboard/invoice'));
  assert.ok(found.has('/dashboard/administrativa'));
  FINANCE_ADMIN_PATHS.forEach((path) => assert.equal(found.has(path), false, path));
});

test('a full admin sees every item of the tree', () => {
  const all = allItems(build()).length;
  assert.equal(allItems(filterClubNav(build(), FULL_ADMIN)).length, all);
});

test('no group is empty after filtering, and parents left without children are dropped', () => {
  [PLAYER, COGNITO_ADMIN, FULL_ADMIN, WORKSPACE_ADMIN, { role: undefined, isFinanceAdmin: false }].forEach(
    (ctx) => {
      filterClubNav(build(), ctx).forEach((group) => {
        assert.ok(group.items.length > 0, `empty group ${group.key}`);
        flatten(group.items).forEach((item) => {
          if (item.children) assert.ok(item.children.length > 0, `empty parent ${item.key}`);
        });
      });
    }
  );

  const groups = [
    { key: 'a', subheader: 'A', items: [{ key: 'only', title: 'x', path: '/x', roles: ['admin'] }] },
    {
      key: 'b',
      subheader: 'B',
      items: [
        { key: 'p', title: 'p', path: '/p', children: [{ key: 'c', title: 'c', path: '/c', financeAdmin: true }] },
        { key: 'q', title: 'q', path: '/q' },
      ],
    },
  ];
  assert.deepEqual(
    filterClubNav(groups, PLAYER).map((group) => [group.key, group.items.map((item) => item.key)]),
    [['b', ['q']]]
  );
});

test('filtering does not mutate the tree', () => {
  const groups = build();
  const before = JSON.stringify(groups);
  filterClubNav(groups, PLAYER);
  assert.equal(JSON.stringify(groups), before);
});

test('isAreaNavEnabled: the per-browser override wins, else the env flag, default off', () => {
  assert.equal(isAreaNavEnabled(undefined, null), false);
  assert.equal(isAreaNavEnabled('off', null), false);
  assert.equal(isAreaNavEnabled('on', null), true);
  assert.equal(isAreaNavEnabled('on', 'off'), false);
  assert.equal(isAreaNavEnabled('off', 'on'), true);
  assert.equal(isAreaNavEnabled(undefined, 'on'), true);
  assert.equal(isAreaNavEnabled('on', 'garbage'), true);
  assert.equal(isAreaNavEnabled('true', null), false);
});
