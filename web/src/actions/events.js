import useSWR from 'swr';
import { useMemo } from 'react';

import axios, { endpoints } from 'src/utils/axios';
import {
  toCalendarItems,
  startOfLocalDayIso,
  eventsReadsEnabled,
  shouldRetryEventsError,
} from 'src/utils/event-view';

import { useGetEvents } from './calendar';

// ----------------------------------------------------------------------

const EVENTS_ENDPOINT = endpoints.events;
const OVERRIDE_KEY = 'sm:events-reads'; // per-browser override: localStorage.setItem('sm:events-reads', 'on'|'off')
const PAGE_SIZE = 100;
const MAX_PAGES = 10;

const swrOptions = {
  revalidateIfStale: true,
  revalidateOnFocus: true,
  revalidateOnReconnect: true,
  shouldRetryOnError: shouldRetryEventsError,
};

function readOverride() {
  try {
    return window.localStorage.getItem(OVERRIDE_KEY);
  } catch (error) {
    return null;
  }
}

export function isEventsReadsOn() {
  return eventsReadsEnabled(import.meta.env.VITE_EVENTS_READS, readOverride());
}

// Every page of one window (follows next_cursor). More than MAX_PAGES pages throws: the hook then falls back.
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

// Upcoming events of a workspace (from local midnight today), in the GET /calendar item shape.
// VITE_EVENTS_READS on: GET /events (Event read model); off, or on any /events error: GET /calendar as before.
export function useGetUpcomingEvents(selectedWorkspace) {
  const on = isEventsReadsOn();
  const workspaceId = selectedWorkspace?.id;
  const since = startOfLocalDayIso(new Date());
  const key =
    on && workspaceId
      ? `${EVENTS_ENDPOINT}?workspace_id=${workspaceId}&since=${encodeURIComponent(since)}&limit=${PAGE_SIZE}`
      : null;

  const { data, isLoading, error, isValidating } = useSWR(key, fetchAllPages, swrOptions);
  const fallback = !on || !!error;
  const calendar = useGetEvents(fallback ? selectedWorkspace : null);

  return useMemo(() => {
    if (fallback) return { ...calendar, eventsSource: 'calendar' };
    const events = toCalendarItems(data);
    return {
      events,
      eventsLoading: isLoading,
      eventsError: error,
      eventsValidating: isValidating,
      eventsEmpty: !isLoading && !events.length,
      eventsSource: 'events',
    };
  }, [fallback, calendar, data, isLoading, error, isValidating]);
}
