// Pure adapters for the canonical club Event (`/events`, snake_case wire: id, workspace_id, type, category, title,
// start_at, end_at, all_day, location, description, color, participants, bookers, scores, opponent, competition_id,
// lineup, images, services, content, tags, publish, staff, calendar_event_id, club_match_id, has_details, ...).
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

// The SWR key of one `/events` list. Filters with no value are left out.
export function listKey(base, { workspaceId, type, since, until, competitionId, limit } = {}) {
  if (!workspaceId) return null;
  const params = [['workspace_id', workspaceId]];
  if (type) params.push(['type', type]);
  if (since) params.push(['since', since]);
  if (until) params.push(['until', until]);
  if (competitionId) params.push(['competition_id', competitionId]);
  if (limit) params.push(['limit', limit]);
  return `${base}?${params.map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&')}`;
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
    participants: event.participants ?? {},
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
    bookers: event.bookers ?? {},
    content: event.content ?? '',
    tags: event.tags ?? [],
    scores: event.scores ?? null,
    createdAt: event.created_at ?? null,
    group: event.workspace_id ?? null,
    calendarEventId: event.calendar_event_id ?? null,
    competitionId: event.competition_id ?? null,
    opponent: event.opponent ?? '',
    lineup: toLineup(event.lineup),
    hasDetails: event.has_details === true,
  };
}

// ── lineup and the engagement match row ──

// The wire lineup (snake_case, `yellow_card`/`red_card`) in the shape the engagement screens use.
export function toLineup(lineup) {
  if (!lineup) return null;
  return {
    entries: (lineup.entries || []).map((e) => ({
      roster_entry_id: e.roster_entry_id,
      called_up: !!e.called_up,
      status: e.status || '',
      minutes: e.minutes ?? 0,
      goals: e.goals ?? 0,
      assists: e.assists ?? 0,
      mvp: !!e.mvp,
      late: !!e.late,
      yellowCard: !!e.yellow_card,
      redCard: !!e.red_card,
    })),
    saved_at: lineup.saved_at ?? null,
  };
}

// The body of PUT /events/{id}/lineup. Stats are never sent: they are written one field at a time by the stat patch
// and the API carries them over on a lineup save.
export function toLineupBody(entries) {
  return {
    entries: (entries || []).map((e) => ({
      roster_entry_id: e.roster_entry_id,
      called_up: !!e.called_up,
      status: e.called_up ? e.status || '' : '',
      minutes: e.called_up ? Number(e.minutes) || 0 : 0,
    })),
  };
}

// A competition match (an Event with `competition_id`) as the engagement row: the match IS the event, so the
// RSVP bookers come with it.
export function toEngagementMatch(event) {
  return {
    id: event.id,
    tournament_id: event.competition_id ?? null,
    date: bogotaDate(event.start_at),
    rival: event.opponent || event.title || '',
    calendar_event_id: event.calendar_event_id ?? null,
    lineup: toLineup(event.lineup),
    bookers: event.bookers ?? {},
    has_details: event.has_details === true,
  };
}

// Newest match first (the engagement lists' order); undated matches last.
export function toEngagementMatches(events) {
  return (events || [])
    .map(toEngagementMatch)
    .sort((a, b) => (b.date || '').localeCompare(a.date || ''));
}

// The lineup after setting several called-up flags (unchanged entries keep everything, stats included).
// `changes`: [{ rosterEntryId, calledUp }].
export function withCalledUp(lineup, changes) {
  const byId = new Map((lineup?.entries || []).map((e) => [e.roster_entry_id, e]));
  (changes || []).forEach(({ rosterEntryId, calledUp }) => {
    const prev = byId.get(rosterEntryId);
    byId.set(
      rosterEntryId,
      prev
        ? { ...prev, called_up: calledUp, ...(!calledUp && { status: '', minutes: 0 }) }
        : { roster_entry_id: rosterEntryId, called_up: calledUp, status: '', minutes: 0 }
    );
  });
  return [...byId.values()];
}

// The called-up changes that make a lineup follow the event's sign-ups: only roster players with an account who
// have a booker (signed up through the event); everyone else stays coach-managed.
export function calledUpChanges(roster, bookers, lineup) {
  const changes = [];
  (roster || []).forEach((player) => {
    if (!player.user_id) return;
    const booker = bookers?.[player.user_id];
    if (!booker) return;
    const approved = booker.approved === true;
    const saved = lineup?.entries?.find((e) => e.roster_entry_id === player.id);
    if ((saved?.called_up ?? false) !== approved) {
      changes.push({ rosterEntryId: player.id, calledUp: approved });
    }
  });
  return changes;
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

// ── the "Convocado" sync of a match lineup with its sign-ups ──

export const MAX_CALLED_UP_SYNC_ATTEMPTS = 3;

// What the sync should write now. `written`: the lineup the last sync saved (the server copy), kept until the cached
// lineup is at least as recent (`saved_at`), so a stale refetch never triggers a second write; `attempts`: writes in
// a row that did not settle (capped). Returns { changes, base, written, capped }: `base` is the lineup to apply the
// changes to.
export function calledUpSyncPlan({ roster, bookers, savedLineup, written, attempts = 0 }) {
  const fresh =
    !written ||
    (!!savedLineup?.saved_at && !!written.saved_at && savedLineup.saved_at >= written.saved_at);
  const base = fresh ? savedLineup : written;
  const keep = fresh ? null : written;
  const changes = calledUpChanges(roster, bookers, base);
  if (!changes.length) return { changes: [], base, written: keep, capped: false };
  if (attempts >= MAX_CALLED_UP_SYNC_ATTEMPTS)
    return { changes: [], base, written: keep, capped: true };
  return { changes, base, written: keep, capped: false };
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

// Optimistic RSVP on cached `/events` items: add or remove the current user from one event.
export function patchParticipation(events, eventId, user, value) {
  if (!Array.isArray(events) || !user?.id) return events;
  return events.map((event) => {
    if (event.id !== eventId) return event;
    const participants = { ...(event.participants || {}) };
    if (value) {
      participants[user.id] = participants[user.id] ?? user.displayName ?? user.name ?? '';
    } else {
      delete participants[user.id];
    }
    return { ...event, participants };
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
