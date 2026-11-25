import { paths } from 'src/routes/paths';

// Where a details or edit page goes back to (utils/club-event-view eventListPath): matches to the match list,
// trainings to attendance (the trainings list), everything else to the calendar.
export const EVENT_LIST_ROUTES = {
  matches: paths.dashboard.events.root,
  trainings: paths.dashboard.attendance.root,
  calendar: paths.dashboard.calendar,
};
