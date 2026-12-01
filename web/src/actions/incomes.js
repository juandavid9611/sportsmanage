import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axiosInstance, { endpoints } from 'src/utils/axios';

// ----------------------------------------------------------------------
// Ingresos del club (finanzas: solo admins de al menos una categoría): plata que entra a una cuenta
// fuera de los cobros (patrocinios, donaciones, rifas, eventos...). Cada ingreso es un movimiento
// de su cuenta, así que el saldo de la cuenta cambia: al crear, editar o anular se refrescan también
// las cuentas. La API habla snake_case como el resto de Finanzas.
//
//   GET  /incomes?include_voided=true&limit=&cursor=   páginas { items, next_cursor } (más nuevos primero)
//   GET  /incomes/{id}
//   POST /incomes                 { date, amount, bank_account_id, category, detail, workspace_id, idempotency_key }
//   PUT  /incomes/{id}            campos a cambiar + expected_version
//   POST /incomes/{id}/void       { reason }

const URL = endpoints.incomes;
const PAGE = 500;

const revalidate = () =>
  Promise.all([
    mutate((key) => typeof key === 'string' && key.startsWith(URL)),
    mutate((key) => typeof key === 'string' && key.startsWith(endpoints.bankAccounts)),
  ]);

// Todas las páginas (sigue next_cursor): cada respuesta de la API queda acotada.
async function fetchAllIncomes(key) {
  const items = [];
  let cursor = null;
  do {
    // eslint-disable-next-line no-await-in-loop
    const res = await axiosInstance.get(URL, {
      params: { include_voided: key.endsWith('include_voided=true'), limit: PAGE, cursor },
    });
    items.push(...(res.data?.items || []));
    cursor = res.data?.next_cursor || null;
  } while (cursor);
  return items;
}

export function useGetIncomes({ includeVoided = false, enabled = true } = {}) {
  const key = enabled ? `${URL}${includeVoided ? '?include_voided=true' : ''}` : null;
  const { data, isLoading, error } = useSWR(key, fetchAllIncomes);
  return useMemo(
    () => ({ incomes: data || [], incomesLoading: isLoading, incomesError: error }),
    [data, isLoading, error]
  );
}

export async function getIncome(id) {
  const res = await axiosInstance.get(`${URL}/${id}`);
  return res.data;
}

export async function createIncome(payload) {
  const res = await axiosInstance.post(URL, payload);
  await revalidate();
  return res.data;
}

// También refresca si falla: tras un 409 (otro admin lo cambió) la lista toma la versión nueva.
export async function updateIncome(id, payload) {
  try {
    const res = await axiosInstance.put(`${URL}/${id}`, payload);
    return res.data;
  } finally {
    await revalidate();
  }
}

export async function voidIncome(id, reason = '') {
  const res = await axiosInstance.post(`${URL}/${id}/void`, { reason });
  await revalidate();
  return res.data;
}
