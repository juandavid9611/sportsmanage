import { useTranslation } from 'react-i18next';
import { useLocation } from 'react-router-dom';

import { paths } from 'src/routes/paths';

import { fDate } from 'src/utils/format-time';
import { mondayOf, localDay } from 'src/utils/training-week';
import { trailTo, trailBack } from 'src/utils/training-trail';

import { noon } from './season/season-options';

// ----------------------------------------------------------------------

const routes = paths.dashboard.trainingSessions;

// Breadcrumbs that go back the way the person came. Each link carries the trail in the state of the navigation;
// opened directly (a notification, a saved address) the page shows `fallback`.
export function useTrail(fallback = []) {
  const { t } = useTranslation();
  const { state } = useLocation();
  const trail = state?.trail || fallback;
  const back = (href) => {
    const earlier = trailBack(trail, href);
    return earlier ? { trail: earlier } : undefined;
  };
  return {
    trail,
    back,
    // State for a link to `href` from this page, `here`: { name, href }.
    to: (href, here) => ({ trail: trailTo(trail, here, href) }),
    links: (name, extra = []) => [
      { name: t('label_dashboard'), href: paths.dashboard.root },
      ...trail.map((crumb) => ({ ...crumb, state: back(crumb.href) })),
      ...extra,
      { name },
    ],
  };
}

export const weekHref = (day, id) => `${routes.week}?date=${mondayOf(day)}${id ? `&id=${id}` : ''}`;

export const weekCrumb = (day, id, t) => ({
  name: t('training_trail_week', { date: fDate(noon(mondayOf(day)), 'D MMM') }),
  href: weekHref(day, id),
});

// Where a session hangs from when it was opened directly.
export const sessionTrail = (session, isStaff, t) =>
  isStaff && session?.microcycleId
    ? [weekCrumb(localDay(session.date), session.microcycleId, t)]
    : [{ name: t('label_training_sessions'), href: routes.list }];
