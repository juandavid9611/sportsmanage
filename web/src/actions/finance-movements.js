import useSWR from 'swr';
import { useMemo } from 'react';

import axiosInstance, { endpoints } from 'src/utils/axios';

// ----------------------------------------------------------------------
// Movimientos del club: GET /finance/movements -> páginas { items, totals, next_cursor, period }.
// La plata que entró (cobros abonados a una cuenta, otros ingresos) o salió (pagos de egresos) por el día en que se
// movió: las mismas filas que suma el Resumen financiero. Se siguen las páginas (cada respuesta queda acotada) y
// `totals` es el de todo lo que coincide (viene igual en cada página).

const PAGE = 500;

async function fetchAllMovements([url, query]) {
  const items = [];
  let cursor = null;
  let first = null;
  do {
    // eslint-disable-next-line no-await-in-loop
    const res = await axiosInstance.get(url, { params: { ...query, limit: PAGE, cursor } });
    first = first || res.data;
    items.push(...(res.data?.items || []));
    cursor = res.data?.next_cursor || null;
  } while (cursor);
  return { items, totals: first?.totals, period: first?.period };
}

export function useGetFinanceMovements(query, enabled = true) {
  const key = enabled ? [endpoints.financeMovements, query] : null;
  const { data, isLoading, error, isValidating } = useSWR(key, fetchAllMovements, {
    keepPreviousData: true,
  });
  return useMemo(
    () => ({
      movements: error ? [] : data?.items || [],
      totals: error ? null : data?.totals,
      movementsLoading: isLoading,
      movementsError: error,
      movementsValidating: isValidating,
    }),
    [data, isLoading, error, isValidating]
  );
}
