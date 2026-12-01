import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axiosInstance, { fetcher, endpoints } from 'src/utils/axios';

// ----------------------------------------------------------------------
// Ingresos del club (finanzas: solo admins de al menos una categoría): plata que entra a una cuenta
// fuera de los cobros (patrocinios, donaciones, rifas, eventos...). Cada ingreso es un movimiento
// de su cuenta, así que el saldo de la cuenta cambia: al crear, editar o anular se refrescan también
// las cuentas. La API habla snake_case como el resto de Finanzas.
//
//   GET  /incomes                 (?include_voided=true para ver también los anulados)
//   POST /incomes                 { date, amount, bank_account_id, category, detail, workspace_id? }
//   PUT  /incomes/{id}            campos a cambiar
//   POST /incomes/{id}/void       { reason }

const URL = endpoints.incomes;

const revalidate = () =>
  Promise.all([
    mutate((key) => typeof key === 'string' && key.startsWith(URL)),
    mutate((key) => typeof key === 'string' && key.startsWith(endpoints.bankAccounts)),
  ]);

export function useGetIncomes({ includeVoided = false, enabled = true } = {}) {
  const key = enabled ? `${URL}${includeVoided ? '?include_voided=true' : ''}` : null;
  const { data, isLoading, error } = useSWR(key, fetcher);
  return useMemo(
    () => ({ incomes: data || [], incomesLoading: isLoading, incomesError: error }),
    [data, isLoading, error]
  );
}

export async function createIncome(payload) {
  const res = await axiosInstance.post(URL, payload);
  await revalidate();
  return res.data;
}

export async function updateIncome(id, payload) {
  const res = await axiosInstance.put(`${URL}/${id}`, payload);
  await revalidate();
  return res.data;
}

export async function voidIncome(id, reason = '') {
  const res = await axiosInstance.post(`${URL}/${id}/void`, { reason });
  await revalidate();
  return res.data;
}
