import { paths } from 'src/routes/paths';

import { CONFIG } from 'src/config-global';

import { Iconify } from 'src/components/iconify';
import { SvgColor } from 'src/components/svg-color';

import { buildClubAreaNav } from './nav-areas';

// ----------------------------------------------------------------------

const icon = (name) => <SvgColor src={`${CONFIG.site.basePath}/assets/icons/navbar/${name}.svg`} />;

const ICONS = {
  job: icon('ic-job'),
  blog: icon('ic-blog'),
  chat: icon('ic-chat'),
  mail: icon('ic-mail'),
  user: icon('ic-user'),
  file: icon('ic-file'),
  lock: icon('ic-lock'),
  event: icon('ic-event'),
  order: icon('ic-order'),
  label: icon('ic-label'),
  blank: icon('ic-blank'),
  kanban: icon('ic-kanban'),
  folder: icon('ic-folder'),
  course: icon('ic-course'),
  banking: icon('ic-banking'),
  booking: icon('ic-booking'),
  invoice: icon('ic-invoice'),
  product: icon('ic-product'),
  calendar: icon('ic-calendar'),
  disabled: icon('ic-disabled'),
  external: icon('ic-external'),
  menuItem: icon('ic-menu-item'),
  ecommerce: icon('ic-ecommerce'),
  analytics: icon('ic-analytics'),
  dashboard: icon('ic-dashboard'),
  parameter: icon('ic-parameter'),
  votaciones: icon('ic-job'),
};

// ----------------------------------------------------------------------

export function getNavData(t, language) {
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
          icon: ICONS.dashboard,
          roles: ['admin', 'user'],
        },
        {
          title: t('calendar'),
          path: paths.dashboard.calendar,
          icon: ICONS.calendar,
          roles: ['admin', 'user'],
          clubOnly: true,
        },
        {
          title: t('payments'),
          path: paths.dashboard.user.invoice.invoiceList,
          icon: ICONS.invoice,
          roles: ['admin', 'user'],
        },
        {
          title: t('nav_documents'),
          path: paths.dashboard.fileManager,
          icon: ICONS.folder,
          roles: ['admin', 'user'],
        },
        {
          title: t('nav_matches'),
          path: paths.dashboard.events.root,
          icon: ICONS.event,
          roles: ['admin', 'user'],
          clubOnly: true,
        },
        {
          title: t('analytics'),
          path: paths.dashboard.analytics.overview,
          icon: ICONS.analytics,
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
          icon: ICONS.product,
          roles: ['admin', 'user'],
          clubOnly: true,
        },
        {
          title: t('label_club_tournaments'),
          path: paths.dashboard.clubTournaments,
          icon: ICONS.event,
          roles: ['admin', 'coach', 'user'],
          clubOnly: true,
        },
        {
          title: t('tournaments'),
          path: paths.dashboard.tournament.root,
          icon: ICONS.event,
          roles: ['admin', 'user'],
          tournamentOnly: true,
        },
        {
          title: t('nav_getting_started_guide'),
          path: paths.dashboard.guide,
          icon: ICONS.blank,
          roles: ['admin', 'user'],
        },
        {
          title: t('nav_trainings'),
          path: paths.dashboard.attendance.root,
          icon: <Iconify icon="solar:running-round-bold" />,
          roles: ['admin', 'user'],
          clubOnly: true,
        },
        {
          title: t('label_training_sessions'),
          path: paths.dashboard.trainingSessions.root,
          icon: <Iconify icon="solar:football-bold-duotone" />,
          roles: ['admin', 'coach', 'user'],
          clubOnly: true,
        },
        {
          title: t('nav_votes'),
          path: paths.dashboard.votaciones.root,
          icon: ICONS.votaciones,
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
          icon: ICONS.user,
          roles: ['admin'],
        },
        {
          title: t('nav_total_payments'),
          path: paths.dashboard.admin.invoice.root,
          icon: ICONS.invoice,
          roles: ['admin'],
        },
        {
          title: t('nav_products'),
          path: paths.dashboard.product.root,
          icon: ICONS.product,
          roles: ['admin'],
          clubOnly: true,
        },
        {
          title: t('nav_orders'),
          path: paths.dashboard.order.root,
          icon: ICONS.order,
          roles: ['admin'],
          clubOnly: true,
        },
        {
          title: t('label_finanzas'),
          path: paths.dashboard.finanzas.root,
          icon: <Iconify icon="solar:wallet-money-bold-duotone" />,
          // Sin `roles`: lo decide `financeAdmin` (admin de alguna categoría del club), ver layout.jsx.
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

// ----------------------------------------------------------------------

// Club sidebar grouped by areas (VITE_NAV_PILLARS). The tree lives in nav-areas.js (pure, tested);
// this only supplies the icons. Tournament accounts and team owners never get this tree.
const AREA_ICONS = {
  dashboard: ICONS.dashboard,
  calendar: ICONS.calendar,
  sportsPanel: <Iconify icon="solar:cup-star-bold-duotone" />,
  training: <Iconify icon="solar:running-round-bold" />,
  competition: <Iconify icon="solar:football-bold-duotone" />,
  votaciones: ICONS.votaciones,
  adminPanel: <Iconify icon="solar:case-round-bold-duotone" />,
  product: ICONS.product,
  order: ICONS.order,
  user: ICONS.user,
  financePanel: <Iconify icon="solar:wallet-money-bold-duotone" />,
  invoice: ICONS.invoice,
  totalPayments: ICONS.invoice,
  expenses: ICONS.label,
  banking: ICONS.banking,
  budget: ICONS.parameter,
  financeTournaments: ICONS.course,
  financeSummary: ICONS.analytics,
  folder: ICONS.folder,
  shop: ICONS.product,
  analytics: ICONS.analytics,
  guide: ICONS.blank,
};

export function getClubAreaNavData(t) {
  return buildClubAreaNav({ t, paths, icons: AREA_ICONS });
}
