import useSWR from 'swr';
import { useMemo } from 'react';

import { fetcher, endpoints } from 'src/utils/axios';

// ----------------------------------------------------------------------
// Sporting career ("Trayectoria"): GET /career/{userId} (club accounts). `userId` omitted = the signed-in user
// (`/career/me`). An admin, or a coach of a workspace the person belongs to, can read anyone's; others get 403.
// The numbers are computed on read from the events, call-ups and stats; see src/utils/career-view.js.

export function useGetCareer(userId, { enabled = true } = {}) {
  const key = enabled ? `${endpoints.career}/${encodeURIComponent(userId || 'me')}` : null;
  const { data, isLoading, error, isValidating } = useSWR(key, fetcher, {
    revalidateOnFocus: false,
  });

  return useMemo(
    () => ({
      career: data,
      careerLoading: isLoading,
      careerError: error,
      careerValidating: isValidating,
    }),
    [data, isLoading, error, isValidating]
  );
}
