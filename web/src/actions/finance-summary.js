import useSWR from 'swr';
import { useMemo } from 'react';

import { fetcher, endpoints } from 'src/utils/axios';

// ----------------------------------------------------------------------
// Resumen financiero del club: GET /finance/summary?date_from=&date_to=&workspace_id=&bank_account_id=
// Todo llega calculado de la API (KPIs, periodo anterior, series de 12 meses); la web nunca baja las filas.

export function useGetFinanceSummary(query, enabled = true) {
  const key = enabled ? [endpoints.financeSummary, { params: query }] : null;
  const { data, isLoading, error, isValidating } = useSWR(key, fetcher, { keepPreviousData: true });

  return useMemo(
    () => ({
      summary: data,
      summaryLoading: isLoading,
      summaryError: error,
      summaryValidating: isValidating,
    }),
    [data, isLoading, error, isValidating]
  );
}
