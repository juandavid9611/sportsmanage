import { createElement } from 'react';
import { Navigate, useParams } from 'react-router-dom';

import { paths } from 'src/routes/paths';

// ----------------------------------------------------------------------
// The event pages moved from /dashboard/tour/* to /dashboard/events/* (plan remove-tour-term, R3). Old links and
// bookmarks redirect here (replace: the old path never stays in the history). Deleted in R4.

function RedirectTo({ to }) {
  const { id = '' } = useParams();
  return createElement(Navigate, { to: typeof to === 'function' ? to(id) : to, replace: true });
}

const redirect = (to) => createElement(RedirectTo, { to });

// Child routes of the dashboard. `new` before `:id` (react-router ranks them anyway; kept explicit).
export const legacyEventRoutes = [
  {
    path: 'tour',
    children: [
      { index: true, element: redirect(paths.dashboard.events.root) },
      { path: 'list', element: redirect(paths.dashboard.events.root) },
      { path: 'new', element: redirect(paths.dashboard.events.new) },
      { path: ':id', element: redirect(paths.dashboard.events.details) },
      { path: ':id/edit', element: redirect(paths.dashboard.events.edit) },
    ],
  },
];
