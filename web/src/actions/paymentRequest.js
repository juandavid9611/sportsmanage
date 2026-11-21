import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axiosInstance, { fetcher, endpoints } from 'src/utils/axios';

// ----------------------------------------------------------------------

const URL = endpoints.paymentRequests;

const invalidateOrder = (orderId) => {
  if (!orderId) return;
  mutate(`${endpoints.orders}/${orderId}`);
  mutate(endpoints.orders);
};

export function useGetPaymentRequests(workspaceId) {
  const url = workspaceId ? `${URL}?workspace_id=${workspaceId}` : null;
  const { data, isLoading, error, isValidating } = useSWR(url, fetcher);

  const memoizedValue = useMemo(
    () => ({
      paymentRequests: data || [],
      paymentRequestsLoading: isLoading,
      paymentRequestsError: error,
      paymentRequestsValidating: isValidating,
      paymentRequestsEmpty: !isLoading && !data?.length,
    }),
    [data, error, isLoading, isValidating]
  );

  return memoizedValue;
}

// Cobros de TODAS las categorías del club (GET /payment_requests/club, solo lectura): para el
// presupuesto de ingresos de Finanzas, que los filtra por `group` en pantalla. A diferencia de
// GET /payment_requests (admin de cuenta o lo propio), lo ve cualquier admin de finanzas del club.
// Todas las mutaciones de cobros invalidan las claves que empiezan por /payment_requests, así que
// al aprobar un abono o marcar un cobro pagado esta lista se refresca sola.
//
// month ('YYYY-MM', opcional): la API devuelve solo los cobros de ese mes (por vencimiento o, si no
// tiene, por fecha de creación) y la clave de SWR lleva el mes. Sin mes devuelve todo el historial.
export function useGetClubPaymentRequests(enabled = true, month = null) {
  const { data, isLoading, error, isValidating } = useSWR(
    enabled ? (month && `${URL}/club?month=${month}`) || `${URL}/club` : null,
    fetcher
  );

  return useMemo(
    () => ({
      paymentRequests: data || [],
      paymentRequestsLoading: isLoading,
      paymentRequestsError: error,
      paymentRequestsValidating: isValidating,
    }),
    [data, error, isLoading, isValidating]
  );
}

export function useGetPaymentRequestsByUser(userId, workspaceId) {
  const url = workspaceId ? `${URL}?user_id=${userId}&workspace_id=${workspaceId}` : `${URL}?user_id=${userId}`;
  const { data, isLoading, error, isValidating } = useSWR(url, fetcher);

  const memoizedValue = useMemo(
    () => ({
      paymentRequests: data || [],
      paymentRequestsLoading: isLoading,
      paymentRequestsError: error,
      paymentRequestsValidating: isValidating,
      paymentRequestsEmpty: !isLoading && !data.length,
    }),
    [data, error, isLoading, isValidating]
  );

  return memoizedValue;
}

export function useGetPaymentRequest(id) {
  const { data, isLoading, error, isValidating } = useSWR(id ? `${URL}/${id}` : null, fetcher);

  const memoizedValue = useMemo(
    () => ({
      paymentRequest: data,
      paymentRequestLoading: isLoading,
      paymentRequestError: error,
      paymentRequestValidating: isValidating,
    }),
    [data, error, isLoading, isValidating]
  );

  return memoizedValue;
}

export async function createPaymentRequests(paymentRequestsData, workspaceId) {
  const url = workspaceId ? `${URL}?workspace_id=${workspaceId}` : URL;
  const res = await axiosInstance.post(url, paymentRequestsData);
  mutate((key) => typeof key === 'string' && key.startsWith(URL));
  return res;
}

export async function updatePaymentRequest(id, paymentRequestData, workspaceId, orderId) {
  paymentRequestData.id = id;
  const url = workspaceId ? `${URL}/${id}?workspace_id=${workspaceId}` : `${URL}/${id}`;
  const res = await axiosInstance.put(url, paymentRequestData);
  mutate((key) => typeof key === 'string' && key.startsWith(URL));
  invalidateOrder(orderId);
  return res;
}

export async function deletePaymentRequest(id, workspaceId) {
  const url = workspaceId ? `${URL}/${id}?workspace_id=${workspaceId}` : `${URL}/${id}`;
  const res = await axiosInstance.delete(url);
  mutate((key) => typeof key === 'string' && key.startsWith(URL));
  return res.data;
}

// Contrato en juandavid9611/jmanage-web#190 (el backend habla camelCase). Crea
// un abono en pending_review SIN monto (amount: null): el jugador solo sube el
// comprobante. No toca paidAmount hasta que el admin lo apruebe con
// reviewPaymentSubmission, indicando el monto real.
export async function submitPaymentProof(id, { fileNames }, workspaceId, orderId) {
  const url = workspaceId ? `${URL}/${id}/submit_payment?workspace_id=${workspaceId}` : `${URL}/${id}/submit_payment`;
  const res = await axiosInstance.post(url, { fileNames });
  mutate((key) => typeof key === 'string' && key.startsWith(URL));
  invalidateOrder(orderId);
  return res.data;
}

// Aprobar lleva `amount` (lo que el jugador realmente pagó, escrito por el admin) y `accountId`
// (cuenta bancaria del club donde entra el dinero; el backend crea el ajuste en la misma transacción).
// Sin cuenta (club sin cuentas) se aprueba como antes. Rechazar no manda monto ni cuenta.
export async function reviewPaymentSubmission({
  id,
  submissionId,
  approve,
  workspaceId,
  orderId,
  amount,
  accountId,
}) {
  const url = workspaceId ? `${URL}/${id}/review_payment?workspace_id=${workspaceId}` : `${URL}/${id}/review_payment`;
  const res = await axiosInstance.post(url, {
    submissionId,
    approve,
    ...(approve && amount != null && { amount }),
    ...(approve && accountId && { accountId }),
  });
  mutate((key) => typeof key === 'string' && key.startsWith(URL));
  // El abono aprobado entra a la cuenta: el saldo y los movimientos cambian.
  if (approve && accountId) mutate((key) => typeof key === 'string' && key.startsWith(endpoints.bankAccounts));
  invalidateOrder(orderId);
  return res.data;
}

export async function generatePresignedUrls(paymentRequestId, files, workspaceId) {
  try {
    files = files.reduce((acc, file) => {
      acc.push({ file_name: file.name, content_type: file.type });
      return acc;
    }, []);
    const url = workspaceId ? `${URL}/${paymentRequestId}/generate-presigned-urls?workspace_id=${workspaceId}` : `${URL}/${paymentRequestId}/generate-presigned-urls`;
    const res = await axiosInstance.post(
      url,
      files
    );
    return res.data;
  } catch (error) {
    console.error('Failed to fetch:', error);
    throw error;
  }
}
