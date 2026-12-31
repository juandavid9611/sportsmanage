import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axiosInstance, { fetcher, endpoints } from 'src/utils/axios';

// ----------------------------------------------------------------------
// Presupuesto mensual del club, en dos piezas (ver docs/plans/finance-backend.md, parte 3):
//
// 1. Catálogo de ítems fijos (ej. "Cancha" $800.000) — se define una vez.
// 2. Cantidades por mes: cada mes solo van los ítems que aplican (quantity >= 1), con el precio de ese mes
//    (`unit_cost`; una fila vieja sin precio sigue el del catálogo). Cuentas en sections/finanzas/budget-logic.js.
//
// El presupuesto es DEL CLUB (2026-11-18): ítems y cantidades de todas las categorías, sin la
// categoría seleccionada en la clave de SWR. Cada ítem guarda su categoría (`workspace_id`), que se
// elige al crear y se puede cambiar al editar; el filtro por categoría se hace en la pantalla.

const ITEMS_URL = endpoints.budgetItems;
const QUANTITIES_URL = endpoints.budgetQuantities;

const revalidate = (baseUrl) => mutate((key) => typeof key === 'string' && key.startsWith(baseUrl));

// ── Catálogo de ítems ──────────────────────────────────────────────────

// Con `includeIncome` también trae los ingresos esperados (`kind: 'income'`), que solo usa el presupuesto.
export function useGetBudgetItems({ includeIncome = false } = {}) {
  const url = includeIncome ? `${ITEMS_URL}?include_income=true` : ITEMS_URL;
  const { data, isLoading, error, isValidating } = useSWR(url, fetcher);

  return useMemo(
    () => ({
      budgetItems: data || [],
      budgetItemsLoading: isLoading,
      budgetItemsError: error,
      budgetItemsValidating: isValidating,
    }),
    [data, error, isLoading, isValidating]
  );
}

// workspaceId = categoría del club donde queda el ítem.
export async function createBudgetItem(itemData, workspaceId) {
  const res = await axiosInstance.post(ITEMS_URL, itemData, {
    params: { workspace_id: workspaceId },
  });
  await revalidate(ITEMS_URL);
  return res.data;
}

// itemData: { category, name, unit_cost, is_active?, workspace_id? } (workspace_id = moverlo de categoría)
export async function updateBudgetItem(id, itemData) {
  const res = await axiosInstance.put(`${ITEMS_URL}/${id}`, itemData);
  await revalidate(ITEMS_URL);
  return res.data;
}

// Borrado lógico (is_active=false): el histórico de meses pasados queda legible.
export async function deactivateBudgetItem(id) {
  const res = await axiosInstance.delete(`${ITEMS_URL}/${id}`);
  await revalidate(ITEMS_URL);
  return res.data;
}

// ── Cantidades mensuales ───────────────────────────────────────────────

function quantitiesUrl(month) {
  return `${QUANTITIES_URL}?month=${month}`;
}

export function useGetBudgetQuantities(month) {
  const url = month ? quantitiesUrl(month) : null;
  const { data, isLoading, error, isValidating } = useSWR(url, fetcher);

  return useMemo(
    () => ({
      budgetQuantities: data || [],
      budgetQuantitiesLoaded: !!data,
      budgetQuantitiesLoading: isLoading,
      budgetQuantitiesError: error,
      budgetQuantitiesValidating: isValidating,
    }),
    [data, error, isLoading, isValidating]
  );
}

// lines: [{item_id, quantity, unit_cost}] — quantity 0 quita el ítem del mes; los ítems que no se listan no
// se tocan. Devuelve la lista del mes (de todo el club) ya guardada y la deja en la caché de SWR.
export async function saveBudgetQuantities(month, lines) {
  const url = quantitiesUrl(month);
  const res = await axiosInstance.put(url, lines);
  await mutate(url, res.data, { revalidate: false });
  return res.data;
}
