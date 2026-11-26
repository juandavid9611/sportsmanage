import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import { paths } from '../routes/paths.js';
import { filterNavByAccountType } from './nav-filter.js';
import { buildLegacyNav, LEGACY_NAV_ICON_KEYS } from './nav-legacy.js';
/* eslint-enable import/extensions */

// Pins the REAL legacy builder (what config-nav-dashboard.jsx::getNavData renders, icons aside).
const t = (key) => key;
const icons = Object.fromEntries(LEGACY_NAV_ICON_KEYS.map((key) => [key, `icon:${key}`]));
const legacyNav = () => buildLegacyNav({ t, paths, icons });

const shape = (groups) =>
  groups.map((group) => ({
    subheader: group.subheader,
    items: group.items.map((item) => [item.title, item.path]),
  }));

test('tournament account: the nav is pinned (titles and paths), finance admin or not', () => {
  // Any new legacy item without `clubOnly` shows up here and fails this pin on purpose.
  [false, true].forEach((isFinanceAdmin) => {
    assert.deepEqual(shape(filterNavByAccountType(legacyNav(), 'tournament', isFinanceAdmin)), [
      {
        subheader: 'SportsManage 9.0.1',
        items: [
          ['nav_home', '/dashboard'],
          ['payments', '/dashboard/invoice/user-list'],
          ['nav_documents', '/dashboard/file-manager'],
          ['tournaments', '/dashboard/tournament'],
          ['nav_getting_started_guide', '/dashboard/guide'],
        ],
      },
      {
        subheader: 'nav_administration',
        items: [
          ['users', '/dashboard/user'],
          ['nav_total_payments', '/dashboard/invoice'],
        ],
      },
    ]);
  });
});

test('every legacy item has an icon from the icon map', () => {
  legacyNav().forEach((group) =>
    group.items.forEach((item) => assert.match(String(item.icon), /^icon:/, item.title))
  );
});

test('club account (flag off): today minus the organizer item, Finanzas only for finance admins', () => {
  const club = shape(filterNavByAccountType(legacyNav(), 'club', false));
  assert.deepEqual(
    club[0].items.map(([title]) => title),
    [
      'nav_home',
      'calendar',
      'payments',
      'nav_documents',
      'nav_matches',
      'analytics',
      'shop',
      'label_club_tournaments',
      'nav_getting_started_guide',
      'nav_trainings',
      'label_training_sessions',
      'nav_votes',
    ]
  );
  assert.deepEqual(
    club[1].items.map(([title]) => title),
    ['users', 'nav_total_payments', 'nav_products', 'nav_orders']
  );

  const finance = shape(filterNavByAccountType(legacyNav(), 'club', true));
  assert.deepEqual(
    finance[1].items.map(([title]) => title),
    ['users', 'nav_total_payments', 'nav_products', 'nav_orders', 'label_finanzas']
  );
});

test('the filter keeps the items untouched (children, roles) and does not mutate its input', () => {
  const input = legacyNav();
  const before = JSON.stringify(input);
  const out = filterNavByAccountType(input, 'club', true);
  assert.equal(JSON.stringify(input), before);
  const analytics = out[0].items.find((item) => item.title === 'analytics');
  assert.equal(analytics.children.length, 3);
  assert.deepEqual(analytics.roles, ['admin', 'user']);
});
