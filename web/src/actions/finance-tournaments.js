import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axiosInstance, { fetcher, endpoints } from 'src/utils/axios';

// ----------------------------------------------------------------------
// Torneos de Finanzas (finanzas del club: solo admins de al menos una categoría). Es el registro
// propio del club para presupuestar un torneo; NO depende de Torneos del Club. La API habla
// snake_case como el resto de Finanzas y no depende de la categoría activa (sin workspace_id).
//
//   GET    /finance-tournaments                 lista con `totals` (esperado, recaudado, gastado)
//   POST   /finance-tournaments                 { name, expected_players, price_per_player, ... }
//   GET    /finance-tournaments/{id}
//   PUT    /finance-tournaments/{id}            { revision, ...campos } (409 si otro admin guardó)
//   DELETE /finance-tournaments/{id}            solo sin cobros ni egresos (409 si no)
//   GET    /finance-tournaments/{id}/summary    { expected, real, ... }
//   POST   /finance-tournaments/{id}/charges    { user_ids, due_date, workspace_id, ... }
//   GET    /payment_requests/club?tournament_id=  cobros del torneo (camelCase, como los cobros)

const ROOT = endpoints.financeTournaments;
const itemUrl = (id) => `${ROOT}/${id}`;
const summaryUrl = (id) => `${itemUrl(id)}/summary`;
const chargesUrl = (id) =>
  `${endpoints.paymentRequests}/club?tournament_id=${encodeURIComponent(id)}`;

// Un 503 (tabla sin desplegar) no se arregla reintentando: no insistir.
const swrOptions = {
  shouldRetryOnError: (error) => error?.status !== 503 && error?.status !== 404,
};

export const revalidateTournaments = () =>
  mutate((key) => typeof key === 'string' && key.startsWith(ROOT));

export function useGetFinanceTournaments(enabled = true) {
  const { data, isLoading, error } = useSWR(enabled ? ROOT : null, fetcher, swrOptions);
  return useMemo(
    () => ({
      financeTournaments: data || [],
      financeTournamentsLoading: isLoading,
      financeTournamentsError: error,
    }),
    [data, isLoading, error]
  );
}

export function useGetFinanceTournament(id) {
  const { data, isLoading, error } = useSWR(id ? itemUrl(id) : null, fetcher, swrOptions);
  return useMemo(
    () => ({ tournament: data, tournamentLoading: isLoading, tournamentError: error }),
    [data, isLoading, error]
  );
}

export function useGetFinanceTournamentSummary(id) {
  const { data, isLoading, error } = useSWR(id ? summaryUrl(id) : null, fetcher, swrOptions);
  return useMemo(
    () => ({ summary: data, summaryLoading: isLoading, summaryError: error }),
    [data, isLoading, error]
  );
}

export function useGetFinanceTournamentCharges(id, enabled = true) {
  const { data, isLoading, error } = useSWR(enabled && id ? chargesUrl(id) : null, fetcher);
  return useMemo(
    () => ({ charges: data || [], chargesLoading: isLoading, chargesError: error }),
    [data, isLoading, error]
  );
}

export async function createFinanceTournament(payload) {
  const res = await axiosInstance.post(ROOT, payload);
  await revalidateTournaments();
  return res.data;
}

export async function updateFinanceTournament(id, payload) {
  const res = await axiosInstance.put(itemUrl(id), payload);
  await revalidateTournaments();
  return res.data;
}

export async function deleteFinanceTournament(id) {
  await axiosInstance.delete(itemUrl(id));
  await revalidateTournaments();
}

// Un cobro por jugador elegido (idempotente en la API). Refresca el torneo y las listas de cobros.
export async function createFinanceTournamentCharges(id, payload) {
  const res = await axiosInstance.post(`${itemUrl(id)}/charges`, payload);
  await Promise.all([
    revalidateTournaments(),
    mutate((key) => typeof key === 'string' && key.startsWith(endpoints.paymentRequests)),
  ]);
  return res.data;
}
