import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axios, { fetcher, endpoints } from 'src/utils/axios';
import {
  listKey,
  isForbidden,
  replaceEvent,
  toLineupBody,
  withCalledUp,
  toClubEventView,
  toCalendarItems,
  patchParticipation,
  toEngagementMatches,
  shouldRetryEventsError,
} from 'src/utils/club-event-view';

import { CATEGORY_COLORS } from 'src/_mock/_calendar';

// ----------------------------------------------------------------------
// The club's events: ONE canonical Event per training, match or other event (`/events`, snake_case wire, see
// ARCHITECTURE.md "Event (canonical)"). Every route takes `?workspace_id=`; the list needs workspace membership
// (an account admin who is not a member of the workspace gets 403: the lists then stay empty).

const URL = endpoints.events;
const PAGE_SIZE = 200; // the API maximum
const MAX_PAGES = 25;

// The list indexes can trail a write by a moment: lists are revalidated again shortly after every write.
const SETTLE_MS = [1500, 5000];

const EMPTY = [];

const isEventsKey = (key) =>
  typeof key === 'string' && (key.startsWith(`${URL}?`) || key.startsWith(`${URL}/`));
const isListKey = (key) => typeof key === 'string' && key.startsWith(`${URL}?`);
const itemKey = (id) => `${URL}/${id}`;
const itemUrl = (path, workspaceId) =>
  `${URL}${path}?workspace_id=${encodeURIComponent(workspaceId)}`;

const swrOptions = {
  revalidateIfStale: true,
  revalidateOnFocus: true,
  revalidateOnReconnect: true,
  shouldRetryOnError: shouldRetryEventsError,
};

// Every page of one list (follows next_cursor). More than MAX_PAGES pages is an error, never retried.
async function fetchAllPages(url) {
  const items = [];
  let cursor = null;
  for (let page = 0; page < MAX_PAGES; page += 1) {
    const pageUrl = cursor ? `${url}&cursor=${encodeURIComponent(cursor)}` : url;
    // eslint-disable-next-line no-await-in-loop
    const res = await axios.get(pageUrl);
    items.push(...(res.data?.items || []));
    cursor = res.data?.next_cursor;
    if (!cursor) return items;
  }
  const tooMany = new Error('Too many event pages');
  tooMany.permanent = true;
  throw tooMany;
}

// Every cached `/events` list and item now, and the lists again after the index settles.
export function revalidateClubEvents() {
  SETTLE_MS.forEach((ms) => setTimeout(() => mutate(isListKey), ms));
  return mutate(isEventsKey);
}

// ----------------------------------------------------------------------

// The events of a workspace, oldest start first. `type`: training | match (matches include friendlies) | other.
// Without `since` the whole history is listed; with it at most 366 days. `competitionId`: the matches of one
// competition (one page, newest first).
export function useGetClubEvents(filters, options) {
  const { workspaceId, type, since, until, competitionId } = filters || {};
  const key = listKey(URL, { workspaceId, type, since, until, competitionId, limit: PAGE_SIZE });
  const { data, isLoading, error, isValidating } = useSWR(key, fetchAllPages, {
    ...swrOptions,
    ...options,
  });

  return useMemo(
    () => ({
      clubEvents: data || EMPTY,
      clubEventsLoading: isLoading,
      clubEventsError: error,
      clubEventsValidating: isValidating,
      clubEventsEmpty: !isLoading && !data?.length,
      clubEventsForbidden: isForbidden(error),
    }),
    [data, error, isLoading, isValidating]
  );
}

// The calendar's events (toCalendarItem: FullCalendar items, colour = the pick or the category colour). Next-events
// passes `since` (local midnight today).
export function useGetCalendarItems(filters, options) {
  const { workspaceId, since } = filters || {};
  const list = useGetClubEvents({ workspaceId, since }, options);
  const {
    clubEvents,
    clubEventsLoading,
    clubEventsError,
    clubEventsValidating,
    clubEventsForbidden,
  } = list;
  const events = useMemo(() => toCalendarItems(clubEvents, CATEGORY_COLORS), [clubEvents]);
  return {
    events,
    eventsLoading: clubEventsLoading,
    eventsError: clubEventsError,
    eventsValidating: clubEventsValidating,
    eventsEmpty: !clubEventsLoading && !events.length,
    eventsForbidden: clubEventsForbidden,
  };
}

// The events with details (bookers, results, images) as details view models (toClubEventView): the set the event
// list, attendance and the votation wizard show (events without details have no bookers to count).
export function useGetClubEventViews(filters, options) {
  const list = useGetClubEvents(filters, options);
  const { clubEvents } = list;
  const views = useMemo(
    () => clubEvents.filter((event) => event.has_details === true).map(toClubEventView),
    [clubEvents]
  );
  return { ...list, clubEvents: views };
}

export function useGetClubEvent(id, options) {
  const { data, isLoading, error, isValidating } = useSWR(id ? itemKey(id) : null, fetcher, {
    ...swrOptions,
    ...options,
  });

  return useMemo(
    () => ({
      clubEvent: data,
      clubEventLoading: isLoading,
      clubEventError: error,
      clubEventValidating: isValidating,
    }),
    [data, error, isLoading, isValidating]
  );
}

// ----------------------------------------------------------------------

// Writes return the stored event as the API answers it (a training's title is the generated one).

export async function createClubEvent(body, workspaceId) {
  const res = await axios.post(itemUrl('', workspaceId), body);
  revalidateClubEvents();
  return res.data;
}

export async function updateClubEvent(id, body, workspaceId) {
  const res = await axios.put(itemUrl(`/${id}`, workspaceId), body);
  await mutate(itemKey(id), res.data, { revalidate: false });
  revalidateClubEvents();
  return res.data;
}

export async function deleteClubEvent(id, workspaceId) {
  const res = await axios.delete(itemUrl(`/${id}`, workspaceId));
  revalidateClubEvents();
  return res.data;
}

// RSVP of the signed-in user. `user` (optional) shows the change in the cached lists at once; on an error they are
// revalidated (the optimistic change goes away).
export async function participateClubEvent(id, value, workspaceId, user) {
  if (user) {
    mutate(isListKey, (events) => patchParticipation(events, id, user, value), {
      revalidate: false,
    });
  }
  try {
    const res = await axios.post(itemUrl(`/${id}/participate`, workspaceId), { value });
    mutate(isListKey, (events) => replaceEvent(events, res.data), { revalidate: false });
    await mutate(itemKey(id), res.data, { revalidate: false });
    return res.data;
  } finally {
    revalidateClubEvents();
  }
}

// One field of one booker: goals | assists | approved | late | yellowCard | redCard | mvp. Returns { bookers }.
export async function patchBooker(id, userId, { name, value }, workspaceId) {
  const res = await axios.patch(itemUrl(`/${id}/bookers/${userId}`, workspaceId), {
    name,
    value: String(value),
  });
  revalidateClubEvents();
  return res.data;
}

// files: File[] -> { urls: { [file name]: presigned PUT url } }
export async function presignClubEventImages(id, files, workspaceId) {
  const specs = files.map((file) => ({ file_name: file.name, content_type: file.type }));
  const res = await axios.post(itemUrl(`/${id}/images/presign`, workspaceId), specs);
  return res.data;
}

// Sets the event's images to these uploaded files. Returns { images }.
export async function addClubEventImages(id, fileNames, workspaceId) {
  const res = await axios.post(itemUrl(`/${id}/images`, workspaceId), fileNames);
  revalidateClubEvents();
  return res.data;
}

// ----------------------------------------------------------------------
// Matches of a club competition (Torneos del Club): a match IS an event with `competition_id`.

// The engagement rows (see toEngagementMatch), newest first.
export function useGetCompetitionMatches(competitionId, workspaceId, options) {
  const { clubEvents, clubEventsLoading, clubEventsError } = useGetClubEvents(
    { workspaceId: competitionId ? workspaceId : null, competitionId, type: 'match' },
    options
  );
  const matches = useMemo(() => toEngagementMatches(clubEvents), [clubEvents]);
  return { matches, matchesLoading: clubEventsLoading, matchesError: clubEventsError };
}

// A match of a competition, all day on `date` ("YYYY-MM-DD", the club's date). It is an event like any other: on
// the calendar, with details.
export async function createCompetitionMatch({ competitionId, date, rival }, workspaceId) {
  const name = rival.trim();
  return createClubEvent(
    {
      category: 'match',
      title: name,
      opponent: name,
      start_at: date,
      all_day: true,
      competition_id: competitionId,
    },
    workspaceId
  );
}

// entries: [{ roster_entry_id, called_up, status: 'titular'|'suplente'|'', minutes }]. Returns the event.
export async function saveLineup(id, entries, workspaceId) {
  const res = await axios.put(itemUrl(`/${id}/lineup`, workspaceId), toLineupBody(entries));
  revalidateClubEvents();
  return res.data;
}

// field: 'goals'|'assists'|'mvp'|'late'|'yellowCard'|'redCard', one at a time. Returns the event.
export async function patchLineupEntryStat(id, rosterEntryId, field, value, workspaceId) {
  const res = await axios.patch(itemUrl(`/${id}/lineup/${rosterEntryId}`, workspaceId), {
    name: field,
    value: String(value),
  });
  revalidateClubEvents();
  return res.data;
}

// Several called-up flags in ONE lineup write (separate writes would each replace the whole lineup).
// `match`: an engagement row; `changes`: [{ rosterEntryId, calledUp }].
export async function setCalledUp(match, changes, workspaceId) {
  return saveLineup(match.id, withCalledUp(match.lineup, changes), workspaceId);
}

// "Delete" in a competition's match list, as before: the match leaves the competition (its lineup goes) and stays
// as an event when it is on the calendar or has details; a bare competition match is deleted.
export async function removeFromCompetition(match, workspaceId) {
  if (!match.calendar_event_id && !match.has_details) {
    return deleteClubEvent(match.id, workspaceId);
  }
  if (match.lineup) {
    await saveLineup(match.id, [], workspaceId);
  }
  return updateClubEvent(match.id, { competition_id: '' }, workspaceId);
}
