// Club sidebar grouped by the owner's areas (plan 2026-11-26-pillars-areas-nav, section 2). Pure (no JSX,
// no React) so it runs under `node --test`: the icons come in as `icons`, the copy as `t`.
//
// Built only for club accounts with the area nav enabled (VITE_NAV_PILLARS / localStorage.navPillars);
// tournament accounts and team owners keep today's nav (config-nav-dashboard.jsx + nav-filter.js).
//
// `roles` are Cognito roles (`admin` | `user`): a coach is a per-workspace membership role and has Cognito
// role `user`, so coaches see what a player sees; the landing pages get their team cards from the server.

/* eslint-disable import/extensions */
import { paths as appPaths } from '../routes/paths.js';
/* eslint-enable import/extensions */

const ALL = ['admin', 'user'];
const ADMIN = ['admin'];

// Icon slots the tree reads from `icons` (config-nav-dashboard.jsx maps each to an SVG or an Iconify icon).
export const AREA_NAV_ICON_KEYS = [
  'dashboard',
  'calendar',
  'sportsPanel',
  'training',
  'competition',
  'votaciones',
  'adminPanel',
  'product',
  'order',
  'user',
  'financePanel',
  'invoice',
  'totalPayments',
  'expenses',
  'banking',
  'budget',
  'financeTournaments',
  'financeSummary',
  'folder',
  'shop',
  'analytics',
  'guide',
];

// The two former sidebar items now reached from the Competencia hub (D3): their routes stay.
export const COMPETENCIA_LINKS = {
  tournaments: appPaths.dashboard.clubTournaments,
  matches: appPaths.dashboard.events.root,
};

export function buildClubAreaNav({ t, paths, icons }) {
  const d = paths.dashboard;
  return [
    {
      key: 'top',
      subheader: 'SportsManage 9.0.1',
      items: [
        { key: 'home', title: t('nav_home'), path: d.root, icon: icons.dashboard, roles: ALL },
        {
          key: 'calendar',
          title: t('calendar'),
          path: d.calendar,
          icon: icons.calendar,
          roles: ALL,
          clubOnly: true,
        },
      ],
    },
    {
      key: 'sports',
      subheader: t('nav_area_sports'),
      items: [
        {
          key: 'sports_panel',
          title: t('nav_sports_panel'),
          path: d.areas.sports,
          icon: icons.sportsPanel,
          roles: ALL,
          clubOnly: true,
        },
        {
          key: 'training',
          title: t('nav_training'),
          path: d.attendance.root,
          icon: icons.training,
          roles: ALL,
          clubOnly: true,
          children: [
            { key: 'attendance', title: t('nav_attendance'), path: d.attendance.root },
            {
              key: 'training_sessions',
              title: t('label_training_sessions'),
              path: d.trainingSessions.root,
            },
          ],
        },
        {
          key: 'competition',
          title: t('nav_competition'),
          path: d.areas.competition,
          icon: icons.competition,
          roles: ALL,
          clubOnly: true,
        },
        {
          key: 'votes',
          title: t('nav_votes'),
          path: d.votaciones.root,
          icon: icons.votaciones,
          roles: ALL,
          clubOnly: true,
        },
      ],
    },
    {
      key: 'admin',
      subheader: t('nav_area_admin'),
      items: [
        {
          key: 'admin_panel',
          title: t('nav_admin_panel'),
          path: d.areas.admin,
          icon: icons.adminPanel,
          roles: ADMIN,
          clubOnly: true,
        },
        {
          key: 'products',
          title: t('nav_products'),
          path: d.product.root,
          icon: icons.product,
          roles: ADMIN,
          clubOnly: true,
        },
        {
          key: 'orders',
          title: t('nav_orders'),
          path: d.order.root,
          icon: icons.order,
          roles: ADMIN,
          clubOnly: true,
        },
        { key: 'users', title: t('users'), path: d.admin.user.list, icon: icons.user, roles: ADMIN },
      ],
    },
    {
      key: 'finance',
      subheader: t('nav_area_finance'),
      items: [
        {
          key: 'finance_panel',
          title: t('nav_finance_panel'),
          path: d.areas.finance,
          icon: icons.financePanel,
          roles: ALL,
          clubOnly: true,
        },
        {
          key: 'payments',
          title: t('payments'),
          path: d.user.invoice.invoiceList,
          icon: icons.invoice,
          roles: ALL,
        },
        {
          key: 'total_payments',
          title: t('nav_total_payments'),
          path: d.admin.invoice.root,
          icon: icons.totalPayments,
          roles: ADMIN,
        },
        // Finance screens: no `roles`, `financeAdmin` decides (admin of any workspace of the club).
        {
          key: 'expenses',
          title: t('label_expenses'),
          path: d.finanzas.root,
          icon: icons.expenses,
          financeAdmin: true,
          clubOnly: true,
        },
        {
          key: 'bank_accounts',
          title: t('label_bank_accounts'),
          path: d.finanzas.accounts,
          icon: icons.banking,
          financeAdmin: true,
          clubOnly: true,
        },
        {
          key: 'budget',
          title: t('label_budget'),
          path: d.finanzas.budget,
          icon: icons.budget,
          financeAdmin: true,
          clubOnly: true,
        },
        {
          key: 'finance_tournaments',
          title: t('label_finanzas_tournaments'),
          path: d.finanzas.tournaments,
          icon: icons.financeTournaments,
          financeAdmin: true,
          clubOnly: true,
        },
        {
          key: 'finance_summary',
          title: t('label_finanzas_summary'),
          path: d.finanzas.summary,
          icon: icons.financeSummary,
          financeAdmin: true,
          clubOnly: true,
        },
      ],
    },
    {
      key: 'more',
      subheader: t('nav_more'),
      items: [
        {
          key: 'documents',
          title: t('nav_documents'),
          path: d.fileManager,
          icon: icons.folder,
          roles: ALL,
        },
        { key: 'shop', title: t('shop'), path: d.shop.root, icon: icons.shop, roles: ALL, clubOnly: true },
        {
          key: 'analytics',
          title: t('analytics'),
          path: d.analytics.overview,
          icon: icons.analytics,
          roles: ALL,
          clubOnly: true,
          children: [
            { key: 'performance', title: t('nav_performance'), path: d.analytics.overview },
            { key: 'scorers', title: t('nav_scorers_and_assists'), path: d.analytics.top },
            { key: 'late_arrivals', title: t('metric_late_arrivals'), path: d.analytics.lateArrives },
          ],
        },
        {
          key: 'guide',
          title: t('nav_getting_started_guide'),
          path: d.guide,
          icon: icons.guide,
          roles: ALL,
        },
      ],
    },
  ];
}

// Every translation key the tree uses (locale-keys.test.js checks them in es and en).
export const AREA_NAV_LOCALE_KEYS = [
  'nav_home',
  'calendar',
  'nav_area_sports',
  'nav_sports_panel',
  'nav_training',
  'nav_attendance',
  'label_training_sessions',
  'nav_competition',
  'nav_votes',
  'nav_area_admin',
  'nav_admin_panel',
  'nav_products',
  'nav_orders',
  'users',
  'nav_area_finance',
  'nav_finance_panel',
  'payments',
  'nav_total_payments',
  'label_expenses',
  'label_bank_accounts',
  'label_budget',
  'label_finanzas_tournaments',
  'label_finanzas_summary',
  'nav_more',
  'nav_documents',
  'shop',
  'analytics',
  'nav_performance',
  'nav_scorers_and_assists',
  'metric_late_arrivals',
  'nav_getting_started_guide',
];

// D7: `role` is the Cognito role the nav shows (`previewRole ? 'user' : user.role`). An item with `roles`
// needs that role; an item with `financeAdmin` needs a finance admin. Parents left without children and
// groups left without items are dropped (an empty group would render a bare subheader).
export function filterClubNav(groups, { role, isFinanceAdmin }) {
  const visible = (item) => {
    if (item.roles && !item.roles.includes(role)) return false;
    if (item.financeAdmin && !isFinanceAdmin) return false;
    return true;
  };

  const filterItems = (items) =>
    items.filter(visible).reduce((acc, item) => {
      if (!item.children) return [...acc, item];
      const children = filterItems(item.children);
      return children.length ? [...acc, { ...item, children }] : acc;
    }, []);

  return groups
    .map((group) => ({ ...group, items: filterItems(group.items) }))
    .filter((group) => group.items.length > 0);
}

// D13: the per-browser override (`localStorage.navPillars` = 'on' | 'off') wins over the build flag.
export function isAreaNavEnabled(envValue, storedValue) {
  if (storedValue === 'on') return true;
  if (storedValue === 'off') return false;
  return envValue === 'on';
}
