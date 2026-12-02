import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import { fetcher, endpoints } from 'src/utils/axios';

// ----------------------------------------------------------------------
// Shop jersey numbers of a workspace: [{ number, status }] for 0..99 (free, taken, reserved, mine). The grid
// rules live in src/utils/jersey-numbers.js.

const URL = endpoints.shopJerseyNumbers;

const isJerseyKey = (key) => Array.isArray(key) && key[0] === URL;

export function useGetJerseyNumbers(workspaceId) {
  const key = workspaceId ? [URL, { params: { workspace_id: workspaceId } }] : null;
  const { data, isLoading, error, isValidating } = useSWR(key, fetcher);

  return useMemo(
    () => ({
      jerseyNumbers: data?.numbers || null,
      jerseyNumbersLoading: isLoading,
      jerseyNumbersError: error,
      jerseyNumbersValidating: isValidating,
    }),
    [data, error, isLoading, isValidating]
  );
}

// After an order (numbers now mine) or a 409 (someone else got one first).
export function refreshJerseyNumbers() {
  return mutate(isJerseyKey, undefined, { revalidate: true });
}
