// Pure adapters for the canonical club Event (`/events`, snake_case wire: id, workspace_id, type, category, title,
// start_at, end_at, all_day, location, description, color, scores, opponent, competition_id, lineup_saved_at, images,
// services, content, tags, publish, staff, calendar_event_id, club_match_id, has_details, ...) and its people:
// `participations`, one row view per (event, person) (requested with `include=participations`; see
// ARCHITECTURE.md "Participation"): `{ id, event_id, person_id, user_id (null for a guest), guest, roster_entry_id,
// name, rsvp ("yes" | "no" | null), attended (true | false | null: no attendance record), late, called_up,
// lineup_status ("starter" | "sub" | ""), minutes, goals, assists, yellow_card, red_card, mvp, updated_at }`.
// One Event is what the calendar item, the details record and the club match were: every screen reads it through
// one of the views below. No imports: unit-tested with `node --test`.

// ── categories and colours ──

// The four categories (owner decision), labelled by the locale keys of the same name:
// match "Partido", training "Entrenamiento", friendly "Amistoso", other "Otro". A friendly is a match.
export const CLUB_EVENT_CATEGORIES = ['match', 'training', 'friendly', 'other'];

// Theme palette key of each category (web-side: the API owns no colour map). The colour of an event is the one the
// user picked; without a pick it is the colour of its category.
export const CATEGORY_PALETTE = {
  match: 'primary',
  training: 'info',
  friendly: 'success',
  other: 'secondary',
};

// The type a category gives (the API rule): readers branch on the type, never on the category.
export function eventTypeOf(category) {
  if (category === 'training') return 'training';
  return category === 'match' || category === 'friendly' ? 'match' : 'other';
}

export const isMatchCategory = (category) => eventTypeOf(category) === 'match';

// The category the form shows for a stored event (legacy events may lack one: their type decides).
export function formCategory(event) {
  if (CLUB_EVENT_CATEGORIES.includes(event?.category)) return event.category;
  return CLUB_EVENT_CATEGORIES.includes(event?.type) ? event.type : 'other';
}

// `colors`: { [category]: css colour } (built from the theme palette by the caller).
export function categoryColor(category, colors) {
  if (!colors) return null;
  return colors[category] ?? colors[eventTypeOf(category)] ?? colors.other ?? null;
}

// ── dates ──

export function toMs(iso) {
  if (!iso) return null;
  const ms = Date.parse(iso);
  return Number.isFinite(ms) ? ms : null;
}

// The `since` of the next-events window: local midnight today, as an ISO instant.
export function startOfLocalDayIso(now) {
  return new Date(now.getFullYear(), now.getMonth(), now.getDate()).toISOString();
}

// "YYYY-MM-DD" of an instant in America/Bogota (the club's date of a match).
export function bogotaDate(iso) {
  const ms = toMs(iso);
  if (ms == null) return null;
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/Bogota',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date(ms));
}

// ── list key ──

// Every `/events` request that answers event views asks for the people as `participations` (since the API's P2
// every view carries them; the parameter is still accepted and changes nothing).
export const INCLUDE_PARTICIPATIONS = 'participations';

// The SWR key of one `/events` list. Filters with no value are left out; the people are always included.
export function listKey(base, { workspaceId, type, since, until, competitionId, limit } = {}) {
  if (!workspaceId) return null;
  const params = [['workspace_id', workspaceId]];
  if (type) params.push(['type', type]);
  if (since) params.push(['since', since]);
  if (until) params.push(['until', until]);
  if (competitionId) params.push(['competition_id', competitionId]);
  if (limit) params.push(['limit', limit]);
  params.push(['include', INCLUDE_PARTICIPATIONS]);
  return `${base}?${params.map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&')}`;
}

// The SWR key of one event (GET /events/{id}), with its people.
export function itemKey(base, id) {
  return `${base}/${id}?include=${INCLUDE_PARTICIPATIONS}`;
}

// ── people of an event (Participation rows) ──

const rowsOf = (event) => (Array.isArray(event?.participations) ? event.participations : []);

// A row's user id (null for a guest; older row views may lack `user_id`).
const userIdOf = (row) => (row.guest ? null : row.user_id ?? row.person_id ?? null);

// The people who signed up ("Confirmados": RSVP yes), in row order: [{ personId, userId, name }].
export function toGoing(participations) {
  return (participations || [])
    .filter((row) => row.rsvp === 'yes')
    .map((row) => ({ personId: row.person_id, userId: userIdOf(row), name: row.name ?? '' }));
}

// The attendance records of an event (user rows with `attended` true or false; a person without one is "Ausente").
export function toAttendance(participations) {
  return (participations || [])
    .filter((row) => !row.guest && row.attended != null)
    .map((row) => ({
      personId: row.person_id,
      userId: userIdOf(row),
      name: row.name ?? '',
      attended: row.attended === true,
      late: !!row.late,
      goals: row.goals ?? 0,
      assists: row.assists ?? 0,
      yellowCard: !!row.yellow_card,
      redCard: !!row.red_card,
      mvp: !!row.mvp,
    }));
}

// { [personId]: attendance entry } of one event's attendance list.
export function attendanceByPerson(attendance) {
  const byPerson = {};
  (attendance || []).forEach((entry) => {
    byPerson[entry.personId] = entry;
  });
  return byPerson;
}

// The attendance grid's status of one person: no record -> "Ausente", attended -> "Asistió", else "Dio aviso".
export const ATTENDANCE_STATUS = { ASISTIO: 'asistio', AVISO: 'aviso', AUSENTE: 'ausente' };

export function attendanceStatus(byPerson, personId) {
  const entry = byPerson?.[personId];
  if (!entry) return ATTENDANCE_STATUS.AUSENTE;
  return entry.attended ? ATTENDANCE_STATUS.ASISTIO : ATTENDANCE_STATUS.AVISO;
}

// One field of one person's attendance entry changed (a view model or a list of them; inputs are not mutated).
export function withAttendanceField(view, personId, field, value) {
  if (!view) return view;
  return {
    ...view,
    attendance: (view.attendance || []).map((entry) =>
      entry.personId === personId ? { ...entry, [field]: value } : entry
    ),
  };
}

// The view field names of the attendance and stat controls -> the Participation patch fields.
const PATCH_FIELDS = {
  attended: 'attended',
  late: 'late',
  goals: 'goals',
  assists: 'assists',
  yellowCard: 'yellow_card',
  redCard: 'red_card',
  mvp: 'mvp',
};
const COUNTER_FIELDS = ['goals', 'assists'];

// The body of PATCH /events/{id}/participations/{person_id} for ONE control: counters as whole numbers, flags as
// booleans (the API refuses strings).
export function toParticipationPatch(field, value) {
  const name = PATCH_FIELDS[field];
  if (!name) throw new Error(`Unknown participation field: ${field}`);
  return { [name]: COUNTER_FIELDS.includes(name) ? Math.trunc(Number(value) || 0) : !!value };
}

// ── Event -> FullCalendar item (calendar and next-events) ──

// `id` is the event id (every /events route takes it). `start`/`end` are epoch ms (next-events compares
// start >= Date). `color` is the picked colour or the category colour; `pickedColor` is the pick only (the form).
export function toCalendarItem(event, colors) {
  const color = event.color || categoryColor(event.category ?? event.type, colors);
  return {
    id: event.id,
    title: event.title ?? '',
    start: toMs(event.start_at),
    end: toMs(event.end_at),
    allDay: !!event.all_day,
    group: event.workspace_id ?? null,
    location: event.location ?? null,
    description: event.description ?? null,
    color,
    textColor: color,
    pickedColor: event.color ?? '',
    category: formCategory(event),
    type: event.type ?? eventTypeOf(event.category),
    competitionId: event.competition_id ?? '',
    opponent: event.opponent ?? '',
    going: toGoing(rowsOf(event)),
    hasDetails: event.has_details === true,
  };
}

// The calendar's events: the ones on the calendar (`calendar_event_id`) with a readable start, sorted by start.
export function toCalendarItems(events, colors) {
  return (events || [])
    .filter((event) => !!event.calendar_event_id && !!event.start_at)
    .map((event) => toCalendarItem(event, colors))
    .filter((item) => Number.isFinite(item.start))
    .sort((a, b) => a.start - b.start);
}

// ── Event -> details view model (event list, details, edit, attendance, votation wizard) ──

// The field names the details screens were written against (`name`, `available.startDate`) on top of the Event.
export function toClubEventView(event) {
  if (!event) return event;
  return {
    id: event.id,
    name: event.title ?? '',
    title: event.title ?? '',
    type: event.type ?? eventTypeOf(event.category),
    category: formCategory(event),
    available: { startDate: toMs(event.start_at), endDate: toMs(event.end_at) },
    allDay: !!event.all_day,
    location: event.location ?? '',
    description: event.description ?? '',
    images: event.images ?? [],
    publish: event.publish ?? 'draft',
    services: event.services ?? [],
    staff: event.staff ?? [],
    attendance: toAttendance(rowsOf(event)),
    callUps: toLineup(rowsOf(event), event.lineup_saved_at)?.entries ?? [],
    lineupSavedAt: event.lineup_saved_at ?? null,
    content: event.content ?? '',
    tags: event.tags ?? [],
    scores: event.scores ?? null,
    createdAt: event.created_at ?? null,
    group: event.workspace_id ?? null,
    calendarEventId: event.calendar_event_id ?? null,
    competitionId: event.competition_id ?? null,
    opponent: event.opponent ?? '',
    hasDetails: event.has_details === true,
  };
}

// ── call-up (lineup) and the engagement match row ──

// Code-point order of the roster entry ids (the API's order).
function byRosterEntry(a, b) {
  if (a.roster_entry_id === b.roster_entry_id) return 0;
  return a.roster_entry_id < b.roster_entry_id ? -1 : 1;
}

// The call-up of a match from its rows (every row with a roster entry: user or guest), by roster entry id, in the
// shape the engagement screens use; `saved_at` is the event's `lineup_saved_at` (set only by a coach's save: the
// match is "registrada"). Null when nobody holds a call-up and none was saved. The server keeps "Convocado"
// following a rostered user's attendance, so a row can be called up before the first save.
export function toLineup(participations, lineupSavedAt) {
  const entries = (participations || [])
    .filter((row) => !!row.roster_entry_id)
    .map((row) => ({
      personId: row.person_id,
      userId: userIdOf(row),
      guest: !!row.guest,
      name: row.name ?? '',
      roster_entry_id: row.roster_entry_id,
      called_up: !!row.called_up,
      lineup_status: row.lineup_status || '',
      minutes: row.minutes ?? 0,
      goals: row.goals ?? 0,
      assists: row.assists ?? 0,
      mvp: !!row.mvp,
      late: !!row.late,
      yellowCard: !!row.yellow_card,
      redCard: !!row.red_card,
    }))
    .sort(byRosterEntry);
  if (!entries.length && !lineupSavedAt) return null;
  return { entries, saved_at: lineupSavedAt ?? null };
}

// The body of PUT /events/{id}/lineup (`lineup_status` starter | sub | ""). Stats are never sent: they are other
// fields of the same rows, written one at a time by the participation patch, and a save never touches them.
export function toLineupBody(entries) {
  return {
    entries: (entries || []).map((e) => ({
      roster_entry_id: e.roster_entry_id,
      called_up: !!e.called_up,
      lineup_status: e.called_up ? e.lineup_status || '' : '',
      minutes: e.called_up ? Number(e.minutes) || 0 : 0,
    })),
  };
}

// A competition match (an Event with `competition_id`) as the engagement row: the match IS the event, so its
// call-up comes from the event's rows.
export function toEngagementMatch(event) {
  return {
    id: event.id,
    tournament_id: event.competition_id ?? null,
    date: bogotaDate(event.start_at),
    rival: event.opponent || event.title || '',
    calendar_event_id: event.calendar_event_id ?? null,
    lineup: toLineup(rowsOf(event), event.lineup_saved_at),
    has_details: event.has_details === true,
  };
}

// Newest match first (the engagement lists' order); undated matches last.
export function toEngagementMatches(events) {
  return (events || [])
    .map(toEngagementMatch)
    .sort((a, b) => (b.date || '').localeCompare(a.date || ''));
}

// ── request bodies ──

const dropUndefined = (body) =>
  Object.fromEntries(Object.entries(body).filter(([, value]) => value !== undefined));

// The calendar form (epoch ms `start`/`end`) as a create/update body. A training sends no title (the API generates
// it); a match or friendly carries its competition and opponent; leaving the match type drops the competition.
// `existing`: the calendar item being edited (undefined on create).
export function toEventBody(values, existing) {
  const type = eventTypeOf(values.category);
  const isMatch = type === 'match';
  const competitionId = isMatch ? values.competitionId || '' : '';
  const opponent = isMatch ? (values.opponent || '').trim() : '';
  return dropUndefined({
    category: values.category,
    title: type === 'training' ? undefined : values.title,
    start_at: values.start ?? undefined,
    end_at: values.end ?? undefined,
    all_day: !!values.allDay,
    location: values.location ?? undefined,
    description: values.description ?? undefined,
    // No pick sends nothing (the category colour shows); clearing a stored pick sends "".
    color: values.color || (existing?.pickedColor ? '' : undefined),
    // "" removes the competition / clears the opponent; omitted leaves them as they are.
    competition_id: competitionId || existing?.competitionId ? competitionId : undefined,
    opponent: opponent || existing?.opponent ? opponent : undefined,
  });
}

// A drag or resize on the calendar (FullCalendar `startStr`/`endStr`). Dropped in the all-day row FullCalendar may
// give no end: `end_at: ""` removes the stored end (an omitted end would keep the old, now earlier, one).
export function toMoveBody({ allDay, start, end }) {
  return { all_day: !!allDay, start_at: start, end_at: end || '' };
}

// The toast after "delete" in a competition's match list, by the server's outcome.
export function competitionRemovalMessageKey(outcome) {
  return outcome === 'deleted' ? 'label_match_deleted' : 'label_match_removed_from_competition';
}

// The list a details or edit page goes back to: matches -> the match list, trainings -> attendance, the rest ->
// the calendar. `routes`: { matches, trainings, calendar }.
export function eventListPath(clubEvent, routes) {
  const type = clubEvent?.type ?? eventTypeOf(clubEvent?.category);
  if (type === 'match') return routes.matches;
  if (type === 'training') return routes.trainings;
  return routes.calendar;
}

// The breadcrumb label key of that list.
export function eventListLabelKey(clubEvent) {
  const type = clubEvent?.type ?? eventTypeOf(clubEvent?.category);
  if (type === 'match') return 'nav_matches';
  if (type === 'training') return 'label_trainings';
  return 'calendar';
}

// The details edit form as an update body (title, dates and location are edited on the calendar).
export function toDetailsBody(values) {
  return dropUndefined({
    content: values.content ?? undefined,
    staff: values.staff ?? undefined,
    services: values.services ?? undefined,
    tags: values.tags ?? undefined,
    scores: values.scores
      ? { home: Number(values.scores.home) || 0, away: Number(values.scores.away) || 0 }
      : undefined,
  });
}

// ── cached lists ──

// Optimistic RSVP on cached `/events` items: the current user's row of one event answers yes or no (a yes without a
// row adds one; the name already there is kept). The server copy replaces it once the request returns.
export function withRsvp(events, eventId, user, value) {
  if (!Array.isArray(events) || !user?.id) return events;
  const rsvp = value ? 'yes' : 'no';
  return events.map((event) => {
    if (event.id !== eventId) return event;
    const rows = rowsOf(event);
    const mine = rows.find((row) => !row.guest && (row.user_id ?? row.person_id) === user.id);
    if (mine) {
      return {
        ...event,
        participations: rows.map((row) => (row === mine ? { ...row, rsvp } : row)),
      };
    }
    if (!value) return event;
    const row = {
      id: `${eventId}#${user.id}`,
      event_id: eventId,
      person_id: user.id,
      user_id: user.id,
      guest: false,
      roster_entry_id: null,
      name: user.displayName ?? user.name ?? '',
      rsvp,
      attended: null,
      late: false,
      called_up: false,
      lineup_status: '',
      minutes: 0,
      goals: 0,
      assists: 0,
      yellow_card: false,
      red_card: false,
      mvp: false,
    };
    return { ...event, participations: [...rows, row] };
  });
}

// A cached list with one event replaced by the server's copy (lists that do not hold it are unchanged).
export function replaceEvent(events, updated) {
  if (!Array.isArray(events) || !updated?.id) return events;
  return events.map((event) => (event.id === updated.id ? updated : event));
}

// SWR retry predicate: permanent failures (403 not a member, 404, 400, 503, the page-limit error) are not retried.
export function shouldRetryEventsError(error) {
  if (error?.permanent) return false;
  return ![400, 403, 404, 503].includes(error?.status);
}

// GET /events needs workspace membership: an account admin who is not a member of the workspace gets 403.
export const isForbidden = (error) => error?.status === 403;
