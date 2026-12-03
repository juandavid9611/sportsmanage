import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axiosInstance, { fetcher, endpoints, publicFetcher } from 'src/utils/axios';

// ----------------------------------------------------------------------

const ME_URL = `${endpoints.playerCards}/me`;

// The card belongs to the active account (club), so the account id is part of the key:
// switching club refetches instead of showing the previous club's card.
export function useGetMyPlayerCard(accountId) {
  const key = accountId ? [ME_URL, { params: { account_id: accountId } }] : null;
  const { data, isLoading, error } = useSWR(key, fetcher, { revalidateOnFocus: false });

  return useMemo(
    () => ({ card: data, cardLoading: isLoading, cardError: error }),
    [data, error, isLoading]
  );
}

export async function rotateMyPlayerCard(accountId) {
  const res = await axiosInstance.post(`${ME_URL}/rotate`, null, {
    params: { account_id: accountId },
  });
  mutate((key) => Array.isArray(key) && key[0] === ME_URL, res.data, { revalidate: false });
  return res.data;
}

// ----------------------------------------------------------------------

export function playerCardVerifyPath({ accountId, userId, token }) {
  return `/carnet/verificar/${encodeURIComponent(accountId)}/${encodeURIComponent(userId)}/${encodeURIComponent(token)}`;
}

export function useVerifyPlayerCard(accountId, userId, token) {
  const key =
    accountId && userId && token
      ? `${endpoints.publicPlayerCards}/${encodeURIComponent(accountId)}/${encodeURIComponent(userId)}/${encodeURIComponent(token)}`
      : null;
  const { data, isLoading, isValidating, error, mutate: retry } = useSWR(key, publicFetcher, {
    revalidateOnFocus: false,
    shouldRetryOnError: false,
  });

  // Only a 404 means "not a valid card"; a network drop or a 5xx is "could not verify", never a rejection.
  return useMemo(
    () => ({
      verified: data,
      verifyLoading: isLoading,
      verifyRetrying: isValidating,
      verifyInvalid: error?.status === 404,
      verifyUnavailable: !!error && error?.status !== 404,
      verifyRetry: () => retry(),
    }),
    [data, error, isLoading, isValidating, retry]
  );
}
