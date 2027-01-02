import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axios, { fetcher, endpoints } from 'src/utils/axios';

// ----------------------------------------------------------------------

const ENDPOINT = endpoints.seasonPlans;

const url = (path, workspaceId, params = {}) =>
  `${ENDPOINT}${path}?${new URLSearchParams({ workspace_id: workspaceId, ...params })}`;

export const revalidateSeasons = () =>
  mutate((key) => typeof key === 'string' && key.startsWith(ENDPOINT));

// Every season of the category, of every coach, newest first.
export function useGetSeasons(workspaceId) {
  const { data, isLoading, error } = useSWR(workspaceId ? url('', workspaceId) : null, fetcher);
  return useMemo(
    () => ({ seasons: data || [], seasonsLoading: isLoading, seasonsError: error }),
    [data, error, isLoading]
  );
}

export function useGetSeason(workspaceId, id) {
  const { data, isLoading, error } = useSWR(
    workspaceId && id ? url(`/${id}`, workspaceId) : null,
    fetcher
  );
  return useMemo(
    () => ({ plan: data || null, planLoading: isLoading, planError: error }),
    [data, error, isLoading]
  );
}

// [{ id, title, start, date, competitionId }] of the category between two days.
export function useGetSeasonMatches(workspaceId, since, until) {
  const { data, isLoading, error } = useSWR(
    workspaceId && since && until ? url('/matches', workspaceId, { since, until }) : null,
    fetcher
  );
  return useMemo(
    () => ({ matches: data || [], matchesLoading: isLoading, matchesError: error }),
    [data, error, isLoading]
  );
}

// The seasons and mesocycles waiting for review in every category I review.
export function useGetSeasonInbox(workspaceId) {
  const { data, error } = useSWR(workspaceId ? url('/inbox', workspaceId) : null, fetcher);
  return useMemo(() => ({ seasonInbox: data || [], seasonInboxError: error }), [data, error]);
}

export function useGetSeasonHistory(workspaceId, id) {
  const { data, error } = useSWR(
    workspaceId && id ? url(`/${id}/history`, workspaceId) : null,
    fetcher
  );
  return useMemo(() => ({ history: data || [], historyError: error }), [data, error]);
}

// ----------------------------------------------------------------------

export async function createSeason(body, workspaceId) {
  const res = await axios.post(url('', workspaceId), body);
  await revalidateSeasons();
  return res.data;
}

// The saved version takes the place of the cached one; the lists are read again.
async function store(request, id, workspaceId) {
  const { data } = await request;
  await mutate(url(`/${id}`, workspaceId), data, { revalidate: false });
  mutate(url('', workspaceId));
  return data;
}

// `body.updatedAt`: the version being edited. 409 when somebody saved after it.
export const updateSeason = (id, body, workspaceId) =>
  store(axios.put(url(`/${id}`, workspaceId), body), id, workspaceId);

export const updateMesocycle = (id, mesocycleId, body, workspaceId) =>
  store(axios.put(url(`/${id}/mesocycles/${mesocycleId}`, workspaceId), body), id, workspaceId);

export const evaluateMesocycle = (id, mesocycleId, body, workspaceId) =>
  store(
    axios.put(url(`/${id}/mesocycles/${mesocycleId}/evaluation`, workspaceId), body),
    id,
    workspaceId
  );

export async function deleteSeason(id, workspaceId) {
  await axios.delete(url(`/${id}`, workspaceId));
  await mutate(url('', workspaceId));
}

// ----------------------------------------------------------------------

async function act(plan, action, body, workspaceId) {
  const data = await store(
    axios.post(url(`/${plan.id}/${action}`, workspaceId), { updatedAt: plan.updatedAt, ...body }),
    plan.id,
    workspaceId
  );
  mutate(url(`/${plan.id}/history`, workspaceId));
  mutate(url('/inbox', workspaceId));
  return data;
}

// `mesocycleId`: one mesocycle; without it, the season itself.
export const submitSeason = (plan, mesocycleId, workspaceId) =>
  act(plan, 'submit', { mesocycleId }, workspaceId);

export const reviewSeason = (plan, mesocycleId, { approved, comment = '' }, workspaceId) =>
  act(plan, 'review', { mesocycleId, approved, comment }, workspaceId);

export const createSeasonVersion = (plan, mesocycleId, workspaceId) =>
  act(plan, 'new-version', { mesocycleId }, workspaceId);

// `comment`: { text, mesocycleId?, replyTo? }
export async function commentSeason(id, comment, workspaceId) {
  await axios.post(url(`/${id}/comments`, workspaceId), comment);
  await mutate(url(`/${id}/history`, workspaceId));
}

export async function resolveSeasonComment(id, commentId, resolved, workspaceId) {
  await axios.put(url(`/${id}/comments/${encodeURIComponent(commentId)}`, workspaceId), {
    resolved,
  });
  await mutate(url(`/${id}/history`, workspaceId));
}
