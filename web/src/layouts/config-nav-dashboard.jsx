import { paths } from 'src/routes/paths';

import { CONFIG } from 'src/config-global';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';
import { SvgColor } from 'src/components/svg-color';

import { PendingBadge } from 'src/sections/training/pending-badge';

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

// The "Nuevo" tag on the Tienda item hides itself after this day (YYYY-MM-DD), so nobody has to remove it by hand.
const SHOP_NEW_TAG_UNTIL = '2027-01-15';

const isShopNew = () => new Date().toISOString().slice(0, 10) <= SHOP_NEW_TAG_UNTIL;

// Amber with dark text: the highest contrast on the dark menu, also over the blue "selected" row.
const NEW_TAG_SX = {
  height: 20,
  px: 1,
  fontSize: 11,
  fontWeight: 800,
  letterSpacing: 0.4,
  textTransform: 'uppercase',
};

export function getNavData(t, language) {
  return [
    // Inicio queda fijo arriba, fuera de los pilares: es la puerta de entrada.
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
          title: t('shop'),
          path: paths.dashboard.shop.root,
          icon: ICONS.product,
          roles: ['admin', 'user'],
          clubOnly: true,
          info: isShopNew() ? (
            <Label color="warning" variant="filled" sx={NEW_TAG_SX}>
              {t('new')}
            </Label>
          ) : undefined,
        },
      ],
    },
    /**
     * Pilar 1: Área deportiva
     */
    {
      subheader: t('nav_area_sports'),
      items: [
        {
          title: t('calendar'),
          path: paths.dashboard.calendar,
          icon: ICONS.calendar,
          roles: ['admin', 'user'],
          clubOnly: true,
        },
        {
          title: t('nav_votes'),
          path: paths.dashboard.votaciones.root,
          icon: ICONS.votaciones,
          roles: ['admin', 'user'],
          clubOnly: true,
        },
        {
          title: t('nav_matches'),
          path: paths.dashboard.events.root,
          icon: ICONS.event,
          roles: ['admin', 'user'],
          clubOnly: true,
        },
        {
          title: t('nav_competition'),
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
          title: t('nav_trainings'),
          path: paths.dashboard.attendance.root,
          icon: <Iconify icon="solar:running-round-bold" />,
          roles: ['admin', 'user'],
          clubOnly: true,
        },
        // Solo para el cuerpo técnico, de lo grande a lo pequeño (ver `planning` en nav-filter.js).
        {
          title: t('planning_title'),
          path: paths.dashboard.trainingSessions.root,
          icon: <Iconify icon="solar:clipboard-list-bold" />,
          planning: 'staff',
          clubOnly: true,
          info: <PendingBadge />,
          children: [
            {
              title: t('training_inbox_title'),
              caption: t('planning_inbox_caption'),
              path: paths.dashboard.trainingSessions.inbox,
              planning: 'reviewer',
              info: <PendingBadge />,
            },
            {
              title: t('training_overview_nav'),
              caption: t('planning_overview_caption'),
              path: paths.dashboard.trainingSessions.overview,
              planning: 'reviewer',
            },
            {
              title: t('season_title'),
              caption: t('planning_season_caption'),
              path: paths.dashboard.trainingSessions.season,
              planning: 'staff',
              deep: true,
            },
            {
              title: t('training_tab_week'),
              caption: t('planning_week_caption'),
              path: paths.dashboard.trainingSessions.week,
              planning: 'staff',
            },
            {
              title: t('planning_sessions'),
              caption: t('planning_sessions_caption'),
              path: paths.dashboard.trainingSessions.list,
              planning: 'staff',
            },
            {
              title: t('task_library'),
              caption: t('planning_library_caption'),
              path: paths.dashboard.trainingSessions.library,
              planning: 'staff',
              deep: true,
            },
          ],
        },
        {
          title: t('label_training_sessions'),
          path: paths.dashboard.trainingSessions.root,
          icon: <Iconify icon="solar:football-bold-duotone" />,
          planning: 'player',
          clubOnly: true,
        },
        {
          title: t('career_nav'),
          path: paths.dashboard.career.root,
          icon: <Iconify icon="solar:cup-star-bold-duotone" />,
          roles: ['admin', 'coach', 'user'],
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
      ],
    },
    /**
     * Pilar 2: Área administrativa
     */
    {
      subheader: t('nav_area_admin'),
      items: [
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
          title: t('users'),
          path: paths.dashboard.admin.user.list,
          icon: ICONS.user,
          roles: ['admin'],
        },
        {
          title: t('nav_partners'),
          path: paths.dashboard.partners.root,
          icon: <Iconify icon="solar:hand-shake-bold-duotone" />,
          roles: ['admin'],
          clubOnly: true,
          children: [
            { title: t('nav_partners_list'), path: paths.dashboard.partners.root },
            { title: t('nav_partners_prices'), path: paths.dashboard.partners.prices },
            { title: t('nav_partners_orders'), path: paths.dashboard.partners.orders },
            { title: t('nav_partners_accounts'), path: paths.dashboard.partners.settlements },
          ],
        },
      ],
    },
    /**
     * Pilar 3: Área financiera
     */
    {
      subheader: t('nav_area_finance'),
      items: [
        {
          title: t('payments'),
          path: paths.dashboard.user.invoice.invoiceList,
          icon: ICONS.invoice,
          roles: ['admin', 'user'],
        },
        {
          title: t('nav_total_payments'),
          path: paths.dashboard.admin.invoice.root,
          icon: ICONS.invoice,
          roles: ['admin'],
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
            { title: t('label_incomes'), path: paths.dashboard.finanzas.incomes },
            { title: t('label_bank_accounts'), path: paths.dashboard.finanzas.accounts },
            { title: t('label_budget'), path: paths.dashboard.finanzas.budget },
            { title: t('label_finanzas_tournaments'), path: paths.dashboard.finanzas.tournaments },
            { title: t('label_movements'), path: paths.dashboard.finanzas.movements },
            { title: t('label_finanzas_summary'), path: paths.dashboard.finanzas.summary },
          ],
        },
      ],
    },
    /**
     * El resto
     */
    {
      subheader: t('nav_area_other'),
      items: [
        {
          title: t('player_card_nav'),
          path: paths.dashboard.playerCard,
          icon: <Iconify icon="solar:card-2-bold-duotone" width={24} />,
          roles: ['admin', 'user'],
          clubOnly: true,
        },
        {
          title: t('nav_documents'),
          path: paths.dashboard.fileManager,
          icon: ICONS.folder,
          roles: ['admin', 'user'],
        },
        {
          title: t('nav_getting_started_guide'),
          path: paths.dashboard.guide,
          icon: ICONS.blank,
          roles: ['admin', 'user'],
        },
      ],
    },
  ];
}
