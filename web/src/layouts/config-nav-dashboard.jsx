import { paths } from 'src/routes/paths';

import { CONFIG } from 'src/config-global';

import { Iconify } from 'src/components/iconify';
import { SvgColor } from 'src/components/svg-color';

import { buildLegacyNav } from './nav-legacy';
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

// Today's nav (flag off, and always for tournament accounts). The tree lives in nav-legacy.js (pure,
// pinned by nav-filter.test.js); this only supplies the icons.
const LEGACY_ICONS = {
  dashboard: ICONS.dashboard,
  calendar: ICONS.calendar,
  invoice: ICONS.invoice,
  folder: ICONS.folder,
  event: ICONS.event,
  analytics: ICONS.analytics,
  product: ICONS.product,
  blank: ICONS.blank,
  trainings: <Iconify icon="solar:running-round-bold" />,
  trainingSessions: <Iconify icon="solar:football-bold-duotone" />,
  votaciones: ICONS.votaciones,
  user: ICONS.user,
  order: ICONS.order,
  finanzas: <Iconify icon="solar:wallet-money-bold-duotone" />,
};

export function getNavData(t, language) {
  return buildLegacyNav({ t, paths, icons: LEGACY_ICONS });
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
