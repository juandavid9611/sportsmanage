import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axiosInstance, { fetcher, endpoints } from 'src/utils/axios';

const URL = endpoints.users;

const enableServer = true;

const swrOptions = {
  revalidateIfStale: enableServer,
  revalidateOnFocus: enableServer,
  revalidateOnReconnect: enableServer,
};

/**
 * `allCategories` omits workspace_id so the API returns every user of the
 * account once, each carrying all of its `memberships: [{workspace_id, role}]`.
 */
export function useGetUsers(selectedWorkspace, includeDisabled = false, allCategories = false) {
  const workspaceId = selectedWorkspace?.id;
  const { data, isLoading, error, isValidating } = useSWR(
    allCategories
      ? `${URL}?include_disabled=${includeDisabled}`
      : `${URL}?workspace_id=${workspaceId}&include_disabled=${includeDisabled}`,
    fetcher
  );

  const memoizedValue = useMemo(
    () => ({
      users: data?.users || [],
      usersLoading: isLoading,
      usersError: error,
      usersValidating: isValidating,
      usersEmpty: !isLoading && !data?.users.length,
    }),
    [data?.users, error, isLoading, isValidating]
  );
  return memoizedValue;
}

/**
 * Team ownership lives on the team record (owner_user_id), not the user
 * record, so the Usuarios list for tournament accounts needs this separately
 * to show which team each team-owner user actually owns.
 */
export function useGetTeamOwnerTeams(enabled) {
  const { data, isLoading, error } = useSWR(enabled ? `${URL}/team-owners` : null, fetcher);

  const memoizedValue = useMemo(
    () => ({
      teamOwnerTeams: data || [],
      teamOwnerTeamsLoading: isLoading,
      teamOwnerTeamsError: error,
    }),
    [data, error, isLoading]
  );
  return memoizedValue;
}

export function useGetUser(userId) {
  const { data, isLoading, error, isValidating } = useSWR(`${URL}/${userId}`, fetcher);

  const memoizedValue = useMemo(
    () => ({
      user: data,
      userLoading: isLoading,
      userError: error,
      userValidating: isValidating,
    }),
    [data, error, isLoading, isValidating]
  );
  return memoizedValue;
}

export async function getUser(userId) {
  return axiosInstance.get(`${URL}/${userId}`).then((res) => res.data);
}

export async function createUser(userData) {
  try {
    const res = await axiosInstance.post(URL, userData);
    mutate((key) => typeof key === 'string' && key.startsWith(URL));
    return res.data;
  } catch (error) {
    return { error: error.message };
  }
}

// Refetches one user's profile and resolves once the fresh data is in the cache.
export function revalidateUser(id) {
  return mutate(`${URL}/${id}`);
}

export async function updateUser(id, userData) {
  userData.id = id;
  const res = await axiosInstance.put(`${URL}/${id}`, userData);
  mutate((key) => typeof key === 'string' && key.startsWith(URL));
  mutate((key) => typeof key === 'string' && key.startsWith('/workspaces'));
  return res.data;
}

export function useGetTourPreferences(userId) {
  const { data, isLoading } = useSWR(userId ? `${URL}/${userId}/tour-preferences` : null, fetcher);
  return { tourPreferences: data || {}, tourPrefsLoading: isLoading };
}

export async function markTourSeen(userId, tourKey) {
  await axiosInstance.put(`${URL}/${userId}/tour-preferences`, { tourKey });
  mutate(`${URL}/${userId}/tour-preferences`);
}

export async function updateUserMetrics(id, metricsData) {
  const res = await axiosInstance.put(`${URL}/${id}/metrics`, metricsData);
  mutate((key) => typeof key === 'string' && key.startsWith(URL));
  return res.data;
}

export async function deleteUser(id) {
  const res = await axiosInstance.delete(`${URL}/${id}`);
  mutate((key) => typeof key === 'string' && key.startsWith(URL));
  return res.data;
}

export function useGetUserMetrics(userId) {
  const { data, isLoading, error, isValidating } = useSWR(`${URL}/${userId}/metrics`, fetcher);

  const memoizedValue = useMemo(
    () => ({
      metrics: data || {},
      metricsLoading: isLoading,
      metricsError: error,
      metricsValidating: isValidating,
    }),
    [data, error, isLoading, isValidating]
  );
  return memoizedValue;
}

export function useGetLateArrives(userId) {
  const { data, isLoading, error, isValidating } = useSWR(`${URL}/${userId}/late_arrives`, fetcher);

  const memoizedValue = useMemo(
    () => ({
      lateArrives: data ?? [],
      lateArrivesLoading: isLoading,
      lateArrivesError: error,
      lateArrivesValidating: isValidating,
    }),
    [data, error, isLoading, isValidating]
  );
  return memoizedValue;
}

export function useGetUserAssistsStats(selectedWorkspace) {
  const workspaceId = selectedWorkspace?.id;
  const { data, isLoading, error, isValidating } = useSWR(
    workspaceId ? `/assists_stats?workspace_id=${workspaceId}` : null,
    fetcher
  );

  const memoizedValue = useMemo(
    () => ({
      stadistics: data || [],
      stadisticsLoading: isLoading,
      stadisticsError: error,
      stadisticsValidating: isValidating,
    }),
    [data, error, isLoading, isValidating]
  );
  return memoizedValue;
}

export async function generatePresignedUrl(userId, file) {
  try {
    const files = [];
    files.push({ file_name: file.name, content_type: file.type });
    const res = await axiosInstance.post(`${URL}/${userId}/generate-presigned-url`, files);
    return res.data;
  } catch (error) {
    console.error('Failed to fetch:', error);
    throw error;
  }
}

export async function updateAvatarUrl(id, avatarUrl) {
  const data = { avatar_url: avatarUrl };
  const res = await axiosInstance.put(`${URL}/${id}/avatar`, data);
  mutate((key) => typeof key === 'string' && key.startsWith(URL));
  return res.data;
}

export async function disableUser(id) {
  const res = await axiosInstance.put(`${URL}/${id}/disable`);
  mutate((key) => typeof key === 'string' && key.startsWith(URL));
  return res.data;
}

export async function enableUser(id) {
  const res = await axiosInstance.put(`${URL}/${id}/enable`);
  mutate((key) => typeof key === 'string' && key.startsWith(URL));
  return res.data;
}

const BULK_STATUS_BATCH_SIZE = 200;

// POST /users/bulk-status does the self/last-admin protection, Cognito handling (shared
// across accounts) and throttling retries server-side — see the API contract in PR #168.
// Capped at 200 userIds per call, so a larger selection is split into sequential batches.
export async function bulkSetUserStatus(userIds, disabled) {
  const batches = [];
  for (let i = 0; i < userIds.length; i += BULK_STATUS_BATCH_SIZE) {
    batches.push(userIds.slice(i, i + BULK_STATUS_BATCH_SIZE));
  }

  // Sequential, not Promise.all: batches exist to respect the API's own cap, not to be fired
  // concurrently — the whole point is to avoid hammering Cognito in parallel.
  const merged = await batches.reduce(async (accPromise, batch) => {
    const acc = await accPromise;
    const { data } = await axiosInstance.post(`${URL}/bulk-status`, { userIds: batch, disabled });
    return {
      disabled: acc.disabled + (data.disabled || 0),
      enabled: acc.enabled + (data.enabled || 0),
      skipped: acc.skipped + (data.skipped || 0),
      failed: acc.failed + (data.failed || 0),
      results: [...acc.results, ...(data.results || [])],
    };
  }, Promise.resolve({ disabled: 0, enabled: 0, skipped: 0, failed: 0, results: [] }));

  mutate((key) => typeof key === 'string' && key.startsWith(URL));
  return merged;
}

export function useGetTopGoalsAndAssists(selectedWorkspace) {
  const workspaceId = selectedWorkspace?.id;
  const { data, isLoading, error, isValidating } = useSWR(
    workspaceId ? `/top_goals_and_assists?workspace_id=${workspaceId}` : null, // Construct the URL with the workspaceId
    fetcher,
    swrOptions
  );

  const topGoalsAndAssists = useMemo(() => data || [], [data]);
  return {
    topGoalsAndAssists,
    isLoading,
    error,
    isValidating,
  };
}
