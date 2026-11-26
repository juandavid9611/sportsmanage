// Today's dashboard nav tree (flag off, and always for tournament accounts), pure so `node --test` can pin
// it (nav-filter.test.js, nav-areas.test.js). config-nav-dashboard.jsx::getNavData supplies the real icons.
// Filtered by account type in nav-filter.js and by `roles` at render time (nav-list.jsx).

export const LEGACY_NAV_ICON_KEYS = [
  'dashboard',
  'calendar',
  'invoice',
  'folder',
  'event',
  'analytics',
  'product',
  'blank',
  'trainings',
  'trainingSessions',
  'votaciones',
  'user',
  'order',
  'finanzas',
];

export function buildLegacyNav({ t, paths, icons }) {
  return [
    /**
     * Overview
     */
    {
      subheader: 'SportsManage 9.0.1',
      items: [
        {
          title: t('nav_home'),
          path: paths.dashboard.root,
          icon: icons.dashboard,
          roles: ['admin', 'user'],
        },
        {
          title: t('calendar'),
          path: paths.dashboard.calendar,
          icon: icons.calendar,
          roles: ['admin', 'user'],
          clubOnly: true,
        },
        {
          title: t('payments'),
          path: paths.dashboard.user.invoice.invoiceList,
          icon: icons.invoice,
          roles: ['admin', 'user'],
        },
        {
          title: t('nav_documents'),
          path: paths.dashboard.fileManager,
          icon: icons.folder,
          roles: ['admin', 'user'],
        },
        {
          title: t('nav_matches'),
          path: paths.dashboard.events.root,
          icon: icons.event,
          roles: ['admin', 'user'],
          clubOnly: true,
        },
        {
          title: t('analytics'),
          path: paths.dashboard.analytics.overview,
          icon: icons.analytics,
          roles: ['admin', 'user'],
          clubOnly: true,
          children: [
            { title: t('nav_performance'), path: paths.dashboard.analytics.overview },
            { title: t('nav_scorers_and_assists'), path: paths.dashboard.analytics.top },
            {
              title: t('metric_late_arrivals'),
              path: paths.dashboard.analytics.lateArrives,
            },
          ],
        },
        {
          title: t('shop'),
          path: paths.dashboard.shop.root,
          icon: icons.product,
          roles: ['admin', 'user'],
          clubOnly: true,
        },
        {
          title: t('label_club_tournaments'),
          path: paths.dashboard.clubTournaments,
          icon: icons.event,
          roles: ['admin', 'coach', 'user'],
          clubOnly: true,
        },
        {
          title: t('tournaments'),
          path: paths.dashboard.tournament.root,
          icon: icons.event,
          roles: ['admin', 'user'],
          tournamentOnly: true,
        },
        {
          title: t('nav_getting_started_guide'),
          path: paths.dashboard.guide,
          icon: icons.blank,
          roles: ['admin', 'user'],
        },
        {
          title: t('nav_trainings'),
          path: paths.dashboard.attendance.root,
          icon: icons.trainings,
          roles: ['admin', 'user'],
          clubOnly: true,
        },
        {
          title: t('label_training_sessions'),
          path: paths.dashboard.trainingSessions.root,
          icon: icons.trainingSessions,
          roles: ['admin', 'coach', 'user'],
          clubOnly: true,
        },
        {
          title: t('nav_votes'),
          path: paths.dashboard.votaciones.root,
          icon: icons.votaciones,
          roles: ['admin', 'user'],
          clubOnly: true,
        },
      ],
    },
    /**
     * Management
     */
    {
      subheader: t('nav_administration'),
      items: [
        {
          title: t('users'),
          path: paths.dashboard.admin.user.list,
          icon: icons.user,
          roles: ['admin'],
        },
        {
          title: t('nav_total_payments'),
          path: paths.dashboard.admin.invoice.root,
          icon: icons.invoice,
          roles: ['admin'],
        },
        {
          title: t('nav_products'),
          path: paths.dashboard.product.root,
          icon: icons.product,
          roles: ['admin'],
          clubOnly: true,
        },
        {
          title: t('nav_orders'),
          path: paths.dashboard.order.root,
          icon: icons.order,
          roles: ['admin'],
          clubOnly: true,
        },
        {
          title: t('label_finanzas'),
          path: paths.dashboard.finanzas.root,
          icon: icons.finanzas,
          // No `roles`: `financeAdmin` decides (admin of any workspace of the club), see nav-filter.js.
          financeAdmin: true,
          clubOnly: true,
          children: [
            { title: t('label_expenses'), path: paths.dashboard.finanzas.root },
            { title: t('label_bank_accounts'), path: paths.dashboard.finanzas.accounts },
            { title: t('label_budget'), path: paths.dashboard.finanzas.budget },
            { title: t('label_finanzas_tournaments'), path: paths.dashboard.finanzas.tournaments },
            { title: t('label_finanzas_summary'), path: paths.dashboard.finanzas.summary },
          ],
        },
      ],
    },
  ];
}
