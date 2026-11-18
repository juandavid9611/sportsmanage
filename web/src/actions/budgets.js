import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axiosInstance, { fetcher, endpoints } from 'src/utils/axios';

// ----------------------------------------------------------------------
// Presupuesto mensual del club, en dos piezas (ver docs/plans/finance-backend.md, parte 3):
//
// 1. Catálogo de ítems fijos (ej. "Cancha" $800.000) — se define una vez.
// 2. Cantidades por mes: cada mes solo se marcan los ítems que aplican (quantity >= 1).
//
// El costo unitario siempre se lee del catálogo actual; presupuestado = unit_cost x quantity se
// calcula en el cliente (ver sections/finanzas/budget-logic.js).

const ITEMS_URL = endpoints.budgetItems;
const QUANTITIES_URL = endpoints.budgetQuantities;

const revalidate = (baseUrl) => mutate((key) => typeof key === 'string' && key.startsWith(baseUrl));

// ── Catálogo de ítems ──────────────────────────────────────────────────

export function useGetBudgetItems(workspaceId) {
  const url = workspaceId ? `${ITEMS_URL}?workspace_id=${workspaceId}` : null;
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

export async function createBudgetItem(itemData, workspaceId) {
  const url = workspaceId ? `${ITEMS_URL}?workspace_id=${workspaceId}` : ITEMS_URL;
  const res = await axiosInstance.post(url, itemData);
  revalidate(ITEMS_URL);
  return res.data;
}

// itemData: { category, name, unit_cost, is_active? }
export async function updateBudgetItem(id, itemData, workspaceId) {
  const url = workspaceId ? `${ITEMS_URL}/${id}?workspace_id=${workspaceId}` : `${ITEMS_URL}/${id}`;
  const res = await axiosInstance.put(url, itemData);
  revalidate(ITEMS_URL);
  return res.data;
}

// Borrado lógico (is_active=false): el histórico de meses pasados queda legible.
export async function deactivateBudgetItem(id, workspaceId) {
  const url = workspaceId ? `${ITEMS_URL}/${id}?workspace_id=${workspaceId}` : `${ITEMS_URL}/${id}`;
  const res = await axiosInstance.delete(url);
  revalidate(ITEMS_URL);
  return res.data;
}

// ── Cantidades mensuales ───────────────────────────────────────────────

function quantitiesUrl(month, workspaceId) {
  return `${QUANTITIES_URL}?workspace_id=${workspaceId}&month=${month}`;
}

export function useGetBudgetQuantities(month, workspaceId) {
  const url = month && workspaceId ? quantitiesUrl(month, workspaceId) : null;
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

// lines: [{item_id, quantity}] — quantity 0 quita el ítem del mes; los ítems que no se listan no
// se tocan. Devuelve la lista del mes ya guardada y la deja en la caché de SWR.
export async function saveBudgetQuantities(month, lines, workspaceId) {
  const url = quantitiesUrl(month, workspaceId);
  const res = await axiosInstance.put(url, lines);
  await mutate(url, res.data, { revalidate: false });
  return res.data;
}
