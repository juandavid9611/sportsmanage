import test from 'node:test';
import assert from 'node:assert/strict';

// Node ESM needs the explicit extension (this file runs with `node --test`, not through Vite).
/* eslint-disable import/extensions */
import { filterNavByAccountType } from './nav-filter.js';
/* eslint-enable import/extensions */

// Stub of today's `getNavData(t)` (config-nav-dashboard.jsx, develop @ 9cf4a1a): same groups, titles (as
// keys, t = identity), paths and flags, without the icons. If getNavData changes, update this stub on purpose.
const todayNav = () => [
  {
    subheader: 'SportsManage 9.0.1',
    items: [
      { title: 'nav_home', path: '/dashboard', roles: ['admin', 'user'] },
      { title: 'calendar', path: '/dashboard/calendar', roles: ['admin', 'user'], clubOnly: true },
      { title: 'payments', path: '/dashboard/invoice/user-list', roles: ['admin', 'user'] },
      { title: 'nav_documents', path: '/dashboard/file-manager', roles: ['admin', 'user'] },
      { title: 'nav_matches', path: '/dashboard/events', roles: ['admin', 'user'], clubOnly: true },
      {
        title: 'analytics',
        path: '/dashboard/analytics',
        roles: ['admin', 'user'],
        clubOnly: true,
        children: [
          { title: 'nav_performance', path: '/dashboard/analytics' },
          { title: 'nav_scorers_and_assists', path: '/dashboard/analytics/top' },
          { title: 'metric_late_arrivals', path: '/dashboard/analytics/late-arrives' },
        ],
      },
      { title: 'shop', path: '/dashboard/shop', roles: ['admin', 'user'], clubOnly: true },
      {
        title: 'label_club_tournaments',
        path: '/dashboard/club-tournaments',
        roles: ['admin', 'coach', 'user'],
        clubOnly: true,
      },
      { title: 'tournaments', path: '/dashboard/tournament', roles: ['admin', 'user'], tournamentOnly: true },
      { title: 'nav_getting_started_guide', path: '/dashboard/guide', roles: ['admin', 'user'] },
      { title: 'nav_trainings', path: '/dashboard/attendance', roles: ['admin', 'user'], clubOnly: true },
      {
        title: 'label_training_sessions',
        path: '/dashboard/training-sessions',
        roles: ['admin', 'coach', 'user'],
        clubOnly: true,
      },
      { title: 'nav_votes', path: '/dashboard/votaciones', roles: ['admin', 'user'], clubOnly: true },
    ],
  },
  {
    subheader: 'nav_administration',
    items: [
      { title: 'users', path: '/dashboard/user', roles: ['admin'] },
      { title: 'nav_total_payments', path: '/dashboard/invoice', roles: ['admin'] },
      { title: 'nav_products', path: '/dashboard/product', roles: ['admin'], clubOnly: true },
      { title: 'nav_orders', path: '/dashboard/order', roles: ['admin'], clubOnly: true },
      {
        title: 'label_finanzas',
        path: '/dashboard/finanzas',
        financeAdmin: true,
        clubOnly: true,
        children: [
          { title: 'label_expenses', path: '/dashboard/finanzas' },
          { title: 'label_bank_accounts', path: '/dashboard/finanzas/accounts' },
          { title: 'label_budget', path: '/dashboard/finanzas/budget' },
          { title: 'label_finanzas_tournaments', path: '/dashboard/finanzas/torneos' },
          { title: 'label_finanzas_summary', path: '/dashboard/finanzas/summary' },
        ],
      },
    ],
  },
];

const shape = (groups) =>
  groups.map((group) => ({
    subheader: group.subheader,
    items: group.items.map((item) => [item.title, item.path]),
  }));

test('tournament account: the nav is pinned to today (titles and paths)', () => {
  // Finance admin or not, a tournament account sees the same thing (Finanzas is clubOnly).
  [false, true].forEach((isFinanceAdmin) => {
    assert.deepEqual(shape(filterNavByAccountType(todayNav(), 'tournament', isFinanceAdmin)), [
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

test('club account (flag off): today minus the organizer item, Finanzas only for finance admins', () => {
  const club = shape(filterNavByAccountType(todayNav(), 'club', false));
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

  const finance = shape(filterNavByAccountType(todayNav(), 'club', true));
  assert.deepEqual(
    finance[1].items.map(([title]) => title),
    ['users', 'nav_total_payments', 'nav_products', 'nav_orders', 'label_finanzas']
  );
});

test('the filter keeps the items untouched (children, roles) and does not mutate its input', () => {
  const input = todayNav();
  const before = JSON.stringify(input);
  const out = filterNavByAccountType(input, 'club', true);
  assert.equal(JSON.stringify(input), before);
  const analytics = out[0].items.find((item) => item.title === 'analytics');
  assert.equal(analytics.children.length, 3);
  assert.deepEqual(analytics.roles, ['admin', 'user']);
});
