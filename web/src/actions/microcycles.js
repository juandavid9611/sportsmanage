import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axios, { fetcher, endpoints } from 'src/utils/axios';

// ----------------------------------------------------------------------

const ENDPOINT = endpoints.microcycles;

const url = (path, workspaceId, params = {}) =>
  `${ENDPOINT}${path}?${new URLSearchParams({ workspace_id: workspaceId, ...params })}`;

// A week and its sessions change together, so both caches are refreshed.
export function revalidateWeeks() {
  return mutate(
    (key) =>
      typeof key === 'string' && (key.startsWith(ENDPOINT) || key.startsWith(endpoints.trainingSessions))
  );
}

// ----------------------------------------------------------------------

// The weeks of the category that touch [since, until] ('YYYY-MM-DD'), of every coach.
export function useGetWeeks(workspaceId, since, until) {
  const { data, isLoading, error } = useSWR(
    workspaceId && since ? url('', workspaceId, { since, until }) : null,
    fetcher
  );
  return useMemo(() => ({ weeks: data || [], weeksLoading: isLoading, weeksError: error }), [data, error, isLoading]);
}

// Match-day label, matches and trainings of each day.
export function useGetWeekCalendar(workspaceId, since, until) {
  const { data, isLoading, error } = useSWR(
    workspaceId && since && until ? url('/calendar', workspaceId, { since, until }) : null,
    fetcher
  );
  return useMemo(
    () => ({ calendar: data || [], calendarLoading: isLoading, calendarError: error }),
    [data, error, isLoading]
  );
}

export function useGetWeek(workspaceId, id) {
  const { data, isLoading, error } = useSWR(workspaceId && id ? url(`/${id}`, workspaceId) : null, fetcher);
  return useMemo(() => ({ week: data || null, weekLoading: isLoading, weekError: error }), [data, error, isLoading]);
}

// ----------------------------------------------------------------------

export async function createWeek(body, workspaceId) {
  const res = await axios.post(url('', workspaceId), body);
  await revalidateWeeks();
  return res.data;
}

// `body.updatedAt`: the version being edited. 409 when somebody saved after it.
export async function updateWeek(id, body, workspaceId) {
  const res = await axios.put(url(`/${id}`, workspaceId), body);
  await mutate(url(`/${id}`, workspaceId), res.data, { revalidate: false });
  return res.data;
}

export async function deleteWeek(id, workspaceId) {
  await axios.delete(url(`/${id}`, workspaceId));
  await revalidateWeeks();
}

export async function addSessionToWeek(id, sessionId, workspaceId) {
  const res = await axios.put(url(`/${id}/sessions/${sessionId}`, workspaceId));
  await revalidateWeeks();
  return res.data;
}

export async function removeSessionFromWeek(id, sessionId, workspaceId) {
  const res = await axios.delete(url(`/${id}/sessions/${sessionId}`, workspaceId));
  await revalidateWeeks();
  return res.data;
}
