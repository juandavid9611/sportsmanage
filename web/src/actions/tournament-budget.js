import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axiosInstance, { fetcher, endpoints } from 'src/utils/axios';

// ----------------------------------------------------------------------
// Presupuesto de los torneos del club (finanzas del club: solo admins de al menos una categoría).
// La API habla snake_case como el resto de Finanzas. El presupuesto no depende de la categoría en la
// que esté parado el usuario, así que las claves de SWR no llevan workspace_id.
//
//   GET  /club-tournaments/{id}/budget           { configured, price_per_player, lines, revision, ... }
//   PUT  /club-tournaments/{id}/budget           { price_per_player, lines, revision }
//   GET  /club-tournaments/{id}/budget/summary   { players, expected, real, ... }
//   POST /club-tournaments/{id}/budget/charges   { due_date, allow_installments, max_installments }
//   GET  /club-tournament-budgets                todos los torneos del club con sus líneas

const budgetUrl = (id) => `${endpoints.clubTournaments}/${id}/budget`;
const summaryUrl = (id) => `${budgetUrl(id)}/summary`;

const revalidateBudgets = () =>
  mutate(
    (key) =>
      typeof key === 'string' &&
      ((key.startsWith(endpoints.clubTournaments) && key.includes('/budget')) ||
        key.startsWith(endpoints.clubTournamentBudgets))
  );

export function useGetTournamentBudget(tournamentId, enabled = true) {
  const { data, isLoading, error } = useSWR(
    enabled && tournamentId ? budgetUrl(tournamentId) : null,
    fetcher
  );
  return useMemo(
    () => ({ budget: data, budgetLoading: isLoading, budgetError: error }),
    [data, isLoading, error]
  );
}

export function useGetTournamentBudgetSummary(tournamentId, enabled = true) {
  const { data, isLoading, error } = useSWR(
    enabled && tournamentId ? summaryUrl(tournamentId) : null,
    fetcher
  );
  return useMemo(
    () => ({ summary: data, summaryLoading: isLoading, summaryError: error }),
    [data, isLoading, error]
  );
}

// Torneos del club (todas las categorías) con sus líneas: el formulario de egreso los ofrece.
export function useGetTournamentBudgets(enabled = true) {
  const { data, isLoading, error } = useSWR(
    enabled ? endpoints.clubTournamentBudgets : null,
    fetcher
  );
  return useMemo(
    () => ({
      tournamentBudgets: data || [],
      tournamentBudgetsLoading: isLoading,
      tournamentBudgetsError: error,
    }),
    [data, isLoading, error]
  );
}

export async function saveTournamentBudget(tournamentId, payload) {
  const res = await axiosInstance.put(budgetUrl(tournamentId), payload);
  await revalidateBudgets();
  return res.data;
}

// Crea un cobro por jugador de la plantilla (idempotente en la API). Refresca el resumen y las
// listas de cobros.
export async function createTournamentCharges(tournamentId, payload) {
  const res = await axiosInstance.post(`${budgetUrl(tournamentId)}/charges`, payload);
  await Promise.all([
    revalidateBudgets(),
    mutate((key) => typeof key === 'string' && key.startsWith(endpoints.paymentRequests)),
  ]);
  return res.data;
}
