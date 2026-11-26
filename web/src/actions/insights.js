import useSWR from 'swr';
import { useMemo } from 'react';

import { fetcher, endpoints } from 'src/utils/axios';

import { insightsKey } from './insights-key';

// ----------------------------------------------------------------------
// Pillar insights (`GET /insights/{pillar}`, read-only): competitive, training, financial. The server
// decides the scope from the caller's memberships; `workspaceId` only narrows it. `days` applies to
// competitive/training, `period` (YYYY-MM) to financial.

const swrOptions = {
  revalidateOnFocus: false,
  dedupingInterval: 60000,
  // 403 / 404 / 503 are answers, not hiccups: show the state, do not retry in a loop.
  shouldRetryOnError: false,
};

export function useGetInsights(pillar, { workspaceId, days, period, enabled = true } = {}) {
  const key =
    enabled && pillar
      ? insightsKey(pillar, { workspace_id: workspaceId, days, period }, endpoints.insights)
      : null;

  const { data, isLoading, isValidating, error, mutate } = useSWR(key, fetcher, swrOptions);

  return useMemo(
    () => ({
      insights: data || null,
      insightsLoading: isLoading,
      insightsError: error || null,
      // HTTP status of the failure (403 no access, 404 pillar not deployed, 503 not configured).
      insightsStatus: error?.status ?? error?.response?.status ?? null,
      insightsValidating: isValidating,
      // No automatic retry; the generic error state offers a button that calls this.
      insightsRetry: () => mutate(),
    }),
    [data, error, isLoading, isValidating, mutate]
  );
}
