// Pure helpers for reading club events from GET /events (the Event read model) in the shape the screens already
// use for GET /calendar items. No imports: unit-tested with `node --test`.

// Event (GET /events item) -> calendar item (GET /calendar shape). `id` is the CALENDAR id: next-events posts it to
// /calendar/{id}/participate. `start`/`end` are epoch ms like /calendar (next-events compares start >= Date).
// tourId/clubMatchId are the paired ids only.
export function toCalendarItem(event) {
  const color = event.color ?? null;
  return {
    id: event.calendar_event_id,
    eventId: event.id,
    title: event.title ?? '',
    start: event.start_at ? Date.parse(event.start_at) : null,
    end: event.end_at ? Date.parse(event.end_at) : null,
    allDay: !!event.all_day,
    group: event.workspace_id ?? null,
    location: event.location ?? null,
    description: event.description ?? null,
    color,
    textColor: color,
    category: event.category ?? null,
    tourId: event.tour_id ?? null,
    clubMatchId: event.club_match_id ?? null,
    participants: event.participants ?? {},
  };
}

// Only calendar-backed events with a start (the set GET /calendar has), sorted by start like useGetEvents.
export function toCalendarItems(events) {
  return (events || [])
    .filter((event) => !!event.calendar_event_id && !!event.start_at)
    .map(toCalendarItem)
    .filter((item) => Number.isFinite(item.start))
    .sort((a, b) => a.start - b.start);
}

// The `since` of the next-events window: local midnight today, as an ISO instant (what next-events filters on).
export function startOfLocalDayIso(now) {
  return new Date(now.getFullYear(), now.getMonth(), now.getDate()).toISOString();
}

const FLAG_VALUES = ['on', 'off'];

// VITE_EVENTS_READS: a per-browser override ('on'/'off') wins, then the env value, then the default (off).
export function eventsReadsEnabled(envValue, overrideValue, defaultValue = 'off') {
  const pick = [overrideValue, envValue, defaultValue]
    .map((value) => String(value ?? '').trim().toLowerCase())
    .find((value) => FLAG_VALUES.includes(value));
  return pick === 'on';
}

// Optimistic RSVP on cached GET /events items: add or remove the current user from one calendar event.
export function patchEventParticipation(events, calendarId, user, value) {
  if (!Array.isArray(events) || !user?.id) return events;
  return events.map((event) => {
    if (event.calendar_event_id !== calendarId) return event;
    const participants = { ...(event.participants || {}) };
    if (value) {
      participants[user.id] = participants[user.id] ?? user.displayName ?? user.name ?? '';
    } else {
      delete participants[user.id];
    }
    return { ...event, participants };
  });
}

// SWR retry predicate for the /events list: permanent failures (403, 404, 503, the page-limit error) are not
// retried (the hook falls back to /calendar at once); anything else keeps SWR's default retry.
export function shouldRetryEventsError(error) {
  if (error?.permanent) return false;
  return ![403, 404, 503].includes(error?.status);
}
