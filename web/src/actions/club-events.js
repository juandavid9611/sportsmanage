import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axios, { fetcher } from 'src/utils/axios';
import {
  listKey,
  isForbidden,
  toClubEventView,
  toCalendarItems,
  toEngagementMatches,
  shouldRetryEventsError,
  itemKey as eventItemKey,
} from 'src/utils/club-event-view';

import { CATEGORY_COLORS } from 'src/_mock/_calendar';
import { PAGE_SIZE, EVENTS_URL, createClubEventsApi } from 'src/actions/club-events-api';

// ----------------------------------------------------------------------
// The club's events: ONE canonical Event per training, match or other event (`/events`, snake_case wire, see
// ARCHITECTURE.md "Event (canonical)"). Every route takes `?workspace_id=`; the list needs workspace membership
// (an account admin who is not a member of the workspace gets 403: the lists then stay empty). Every list, item and
// write key asks for `include=participations`: the event's people come as one row per person.

const URL = EVENTS_URL; // endpoints.events

// The list indexes can trail a write by a moment: lists are revalidated again shortly after every write.
const SETTLE_MS = [1500, 5000];

const EMPTY = [];

const isEventsKey = (key) =>
  typeof key === 'string' && (key.startsWith(`${URL}?`) || key.startsWith(`${URL}/`));
const isListKey = (key) => typeof key === 'string' && key.startsWith(`${URL}?`);
const itemKey = (id) => eventItemKey(URL, id);
const swrOptions = {
  revalidateIfStale: true,
  revalidateOnFocus: true,
  revalidateOnReconnect: true,
  shouldRetryOnError: shouldRetryEventsError,
};

// Every cached `/events` list and item now, and the lists again after the index settles.
export function revalidateClubEvents() {
  SETTLE_MS.forEach((ms) => setTimeout(() => mutate(isListKey), ms));
  return mutate(isEventsKey);
}

// The requests (actions/club-events-api.js) on the real client and the SWR cache. Writes return the stored event as
// the API answers it (a training's title is the generated one).
const api = createClubEventsApi({
  http: axios,
  revalidate: revalidateClubEvents,
  patchLists: (updater) => mutate(isListKey, updater, { revalidate: false }),
  setItem: (id, data) => mutate(itemKey(id), data, { revalidate: false }),
});

const { fetchAllPages } = api;

export const {
  createClubEvent, // (body, workspaceId, { notify, competitionOnly })
  updateClubEvent,
  deleteClubEvent,
  participateClubEvent, // (id, value, workspaceId, user)
  patchParticipation, // (id, personId, fields, workspaceId): attendance/stat fields of one person -> the row
  presignClubEventImages, // File[] -> { urls: { [file name]: presigned PUT url } }
  addClubEventImages, // sets the event's images to these uploaded files -> { images }
  presignClubEventMedia, // gallery of a match: [{ file, contentType }] -> [{ file_name, key, url }]
  addClubEventMedia, // appends uploaded keys to the gallery -> [{ key, url, kind }]
  removeClubEventMedia, // removes one key from the gallery (and storage) -> [{ key, url, kind }]
  createStandaloneEvent, // the create screen: notify=false, on the calendar, with details
  createCompetitionMatch, // off the calendar, no details, no notice (competition_only)
  saveLineup, // entries: [{ roster_entry_id, called_up, lineup_status, minutes }] -> the event
  removeFromCompetition, // -> { event_id, outcome: 'removed_from_competition' | 'deleted' }
} = api;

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

// The events with details (attendance, results, images) as details view models (toClubEventView): the set the
// event list, attendance and the votation wizard show (events without details have no attendance to count).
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
