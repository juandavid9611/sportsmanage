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

// ----------------------------------------------------------------------

// Every coach of the categories I review, with their week in the dates or without one.
export function useGetWeekInbox(workspaceId, since, until) {
  const { data, isLoading, error } = useSWR(
    workspaceId && since ? url('/inbox', workspaceId, { since, until }) : null,
    fetcher
  );
  return useMemo(() => ({ inbox: data || [], inboxLoading: isLoading, inboxError: error }), [data, error, isLoading]);
}

// What each coach of the categories I review planned and trained in some whole weeks.
export function useGetTrainingOverview(workspaceId, since, until) {
  const { data, isLoading, error } = useSWR(
    workspaceId && since ? url('/overview', workspaceId, { since, until }) : null,
    fetcher
  );
  return useMemo(
    () => ({ overview: data || [], overviewLoading: isLoading, overviewError: error }),
    [data, error, isLoading]
  );
}

export function useGetWeekHistory(workspaceId, id) {
  const { data, isLoading, error } = useSWR(workspaceId && id ? url(`/${id}/history`, workspaceId) : null, fetcher);
  return useMemo(
    () => ({ history: data || [], historyLoading: isLoading, historyError: error }),
    [data, error, isLoading]
  );
}

async function act(id, action, body, workspaceId) {
  const res = await axios.post(url(`/${id}/${action}`, workspaceId), body);
  await revalidateWeeks();
  return res.data;
}

// `updatedAt` is the version on the screen: 409 when the week changed after it.
export const submitWeek = (week, workspaceId) => act(week.id, 'submit', { updatedAt: week.updatedAt }, workspaceId);

export const reviewWeek = (week, { approved, comment = '', sessions = [] }, workspaceId) =>
  act(week.id, 'review', { updatedAt: week.updatedAt, approved, comment, sessions }, workspaceId);

export const createWeekVersion = (week, sessionIds, workspaceId) =>
  act(week.id, 'new-version', { updatedAt: week.updatedAt, sessionIds }, workspaceId);

// `comment`: { text, sessionId?, replyTo? }
export const commentWeek = (id, comment, workspaceId) => act(id, 'comments', comment, workspaceId);

export async function resolveWeekComment(id, commentId, resolved, workspaceId) {
  await axios.put(url(`/${id}/comments/${encodeURIComponent(commentId)}`, workspaceId), { resolved });
  await mutate(url(`/${id}/history`, workspaceId));
}
