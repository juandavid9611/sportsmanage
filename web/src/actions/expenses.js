import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axiosInstance, { fetcher, endpoints } from 'src/utils/axios';

import { uploadFileToS3 } from './filesS3';

// ----------------------------------------------------------------------
// Finanzas del club: egresos, con flujo pendiente → aprobado → pagado.
// Reemplaza el seguimiento manual que hoy se lleva en un Excel — ver el
// contrato de API completo en el issue del módulo de Finanzas.
//
// Los egresos son DEL CLUB (2026-11-18): la clave de SWR no lleva la
// categoría seleccionada, así que al cambiar de categoría no cambian. Cada
// egreso guarda su categoría (`workspace_id`): se elige al crear y se puede
// cambiar al editar (`workspace_id` en el cuerpo del PUT).

const URL = endpoints.expenses;

const revalidateAll = () => mutate((key) => typeof key === 'string' && key.startsWith(URL));

// month ('YYYY-MM', opcional): la API devuelve solo los egresos de ese mes (por `expense_date`) y la clave
// de SWR lleva el mes. Sin mes devuelve todo el historial (lista de egresos).
export function useGetExpenses(enabled = true, month = null) {
  const { data, isLoading, error, isValidating } = useSWR(
    enabled ? (month && `${URL}?month=${month}`) || URL : null,
    fetcher
  );

  return useMemo(
    () => ({
      expenses: data || [],
      expensesLoading: isLoading,
      expensesError: error,
      expensesValidating: isValidating,
      expensesEmpty: !isLoading && !data?.length,
    }),
    [data, error, isLoading, isValidating]
  );
}

export function useGetExpense(id) {
  const { data, isLoading, error, isValidating } = useSWR(id ? `${URL}/${id}` : null, fetcher);

  return useMemo(
    () => ({
      expense: data,
      expenseLoading: isLoading,
      expenseError: error,
      expenseValidating: isValidating,
    }),
    [data, error, isLoading, isValidating]
  );
}

// workspaceId = categoría del club donde queda registrado el egreso.
export async function createExpense(expenseData, workspaceId) {
  const res = await axiosInstance.post(URL, expenseData, { params: { workspace_id: workspaceId } });
  revalidateAll();
  return res.data;
}

export async function updateExpense(id, expenseData) {
  const res = await axiosInstance.put(`${URL}/${id}`, expenseData);
  revalidateAll();
  return res.data;
}

// Solo permitido server-side mientras status='pendiente'.
export async function deleteExpense(id) {
  const res = await axiosInstance.delete(`${URL}/${id}`);
  revalidateAll();
  return res.data;
}

// ── Flujo pendiente → aprobado → pagado ──────────────────────────────

export async function approveExpense(id) {
  const res = await axiosInstance.post(`${URL}/${id}/approve`, {});
  revalidateAll();
  return res.data;
}

export async function rejectExpense(id, reason) {
  const res = await axiosInstance.post(`${URL}/${id}/reject`, { reason });
  revalidateAll();
  return res.data;
}

// payment: { amount?, account_id, paid_at, file_names? } — `amount` vacío
// paga el saldo completo; se puede llamar varias veces para cuotas.
export async function markExpensePaid(id, payment) {
  const res = await axiosInstance.post(`${URL}/${id}/mark-paid`, payment);
  revalidateAll();
  return res.data;
}

// ── Comprobantes de pago (reemplazables, no de una sola subida) ─────

async function uploadExpenseProofFiles(expenseId, files) {
  if (!files.length) return [];
  const url = `${URL}/${expenseId}/generate-presigned-urls`;
  const fileMetadata = files.map((file) => ({ file_name: file.name, content_type: file.type }));

  const res = await axiosInstance.post(url, fileMetadata);
  // Mismo formato que payments/productos: { urls: { "<file_name>": "<url>" } }.
  const { urls } = res.data;

  // fetch does not reject on HTTP errors, so check each PUT explicitly —
  // otherwise an expired/forbidden presigned URL would still record the
  // filename in proof_images as if the upload had actually succeeded.
  return Promise.all(
    files.map(async (file) => {
      const uploadRes = await uploadFileToS3(file, urls[file.name]);
      if (!uploadRes.ok) throw new Error(`Image upload failed (${uploadRes.status})`);
      return file.name;
    })
  );
}

// images: array mixto de rutas ya subidas (string) y archivos nuevos
// (File) — igual al patrón de processProductImages, para que un tesorero
// pueda quitar/agregar capturas de pantalla sin perder las que ya subió.
export async function processExpenseProofImages(expenseId, images) {
  if (!images?.length) return [];
  const existingPaths = images.filter((image) => typeof image === 'string');
  const newFiles = images.filter((image) => image instanceof File);
  const newPaths = await uploadExpenseProofFiles(expenseId, newFiles);
  return [...existingPaths, ...newPaths];
}
