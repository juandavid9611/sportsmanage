import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axiosInstance, { fetcher, endpoints } from 'src/utils/axios';

// ----------------------------------------------------------------------
// Finanzas del club: cuentas (bancarias o efectivo) por las que pasa la
// plata. `balance` llega calculado del backend en cada GET — nunca se
// guarda ni se recalcula en el cliente (ver el contrato de API en el
// issue del módulo de Finanzas).
//
// Las cuentas son DEL CLUB (2026-11-18): la clave de SWR no lleva la
// categoría seleccionada, así que al cambiar de categoría no cambian.
// `workspace_id` solo se manda al crear (categoría donde queda la cuenta).

const URL = endpoints.bankAccounts;

const revalidateAll = () => mutate((key) => typeof key === 'string' && key.startsWith(URL));

// enabled=false no pide nada (p. ej. cuentas de torneo, que no tienen finanzas).
export function useGetBankAccounts(enabled = true) {
  const { data, isLoading, error, isValidating } = useSWR(enabled ? URL : null, fetcher);

  return useMemo(
    () => ({
      bankAccounts: data || [],
      bankAccountsLoading: isLoading,
      bankAccountsError: error,
      bankAccountsValidating: isValidating,
      bankAccountsEmpty: !isLoading && !data?.length,
    }),
    [data, error, isLoading, isValidating]
  );
}

export function useGetBankAccount(id) {
  const { data, isLoading, error, isValidating } = useSWR(id ? `${URL}/${id}` : null, fetcher);

  return useMemo(
    () => ({
      bankAccount: data,
      bankAccountLoading: isLoading,
      bankAccountError: error,
      bankAccountValidating: isValidating,
    }),
    [data, error, isLoading, isValidating]
  );
}

// workspaceId = categoría del club donde queda registrada la cuenta.
export async function createBankAccount(accountData, workspaceId) {
  const res = await axiosInstance.post(URL, accountData, { params: { workspace_id: workspaceId } });
  revalidateAll();
  return res.data;
}

export async function updateBankAccount(id, accountData) {
  const res = await axiosInstance.put(`${URL}/${id}`, accountData);
  revalidateAll();
  return res.data;
}

// Siempre borrado lógico del lado del backend (is_active=false) — una
// cuenta con egresos históricos nunca se puede borrar de verdad.
export async function deleteBankAccount(id) {
  const res = await axiosInstance.delete(`${URL}/${id}`);
  revalidateAll();
  return res.data;
}

// ── Ajustes de cuenta (plata que entra sin ser el pago de un egreso) ──

export function useGetBankAccountAdjustments(accountId) {
  const url = accountId ? `${URL}/${accountId}/adjustments` : null;
  const { data, isLoading, error, isValidating } = useSWR(url, fetcher);

  return useMemo(
    () => ({
      adjustments: data || [],
      adjustmentsLoading: isLoading,
      adjustmentsError: error,
      adjustmentsValidating: isValidating,
    }),
    [data, error, isLoading, isValidating]
  );
}

export async function createBankAccountAdjustment(accountId, adjustmentData) {
  const res = await axiosInstance.post(`${URL}/${accountId}/adjustments`, adjustmentData);
  revalidateAll();
  return res.data;
}
