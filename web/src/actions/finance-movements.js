import useSWR from 'swr';
import { useMemo } from 'react';

import { fetcher, endpoints } from 'src/utils/axios';

// ----------------------------------------------------------------------
// Movimientos del club: GET /finance/movements -> { items, totals, next_cursor, period }.
// La plata que entró (cobros abonados a una cuenta, otros ingresos) o salió (pagos de egresos) por el día en que se
// movió: las mismas filas que suma el Resumen financiero. UNA sola petición por pantalla (cada página volvería a leer
// la historia del club): las filas más recientes hasta el tope de la API y los totales de todo lo que coincide.
// `truncated` = hay más filas que el tope (la pantalla pide acotar el periodo o los filtros).

export const MOVEMENTS_CAP = 2000;

export function useGetFinanceMovements(query, enabled = true) {
  const key = enabled
    ? [endpoints.financeMovements, { params: { ...query, limit: MOVEMENTS_CAP } }]
    : null;
  const { data, isLoading, error, isValidating } = useSWR(key, fetcher, { keepPreviousData: true });
  return useMemo(
    () => ({
      movements: error ? [] : data?.items || [],
      totals: error ? null : data?.totals,
      truncated: !error && !!data?.next_cursor,
      movementsLoading: isLoading,
      movementsError: error,
      movementsValidating: isValidating,
    }),
    [data, isLoading, error, isValidating]
  );
}
