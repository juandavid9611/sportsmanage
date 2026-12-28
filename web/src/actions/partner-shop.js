import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import { UploadError } from 'src/utils/upload-errors';
import axiosInstance, { fetcher, endpoints } from 'src/utils/axios';

import { uploadFileToS3 } from 'src/actions/filesS3';

// Tienda de aliados. Tres miradas sobre los mismos datos:
// - el aliado comercial (/partner-portal/products|orders|summary),
// - el jugador o miembro del club (/partner-shop: catálogo, pedir, mis pedidos),
// - el admin del club (/partner-shop/admin/orders).

const PORTAL = endpoints.partnerPortal;
const SHOP = endpoints.partnerShop;

const swrOptions = { revalidateOnFocus: false };

function revalidateShop() {
  return mutate(
    (key) => typeof key === 'string' && (key.startsWith(`${PORTAL}/`) || key.startsWith(SHOP))
  );
}

function useList(url, name) {
  const { data, isLoading, error } = useSWR(url, fetcher, swrOptions);
  return useMemo(
    () => ({
      [name]: data || [],
      [`${name}Loading`]: isLoading,
      [`${name}Error`]: error,
      [`${name}Empty`]: !isLoading && !error && !data?.length,
    }),
    [data, error, isLoading, name]
  );
}

// ---- aliado comercial ---------------------------------------------------------------------------------------------

export function useGetMyPartnerProducts() {
  return useList(`${PORTAL}/products`, 'products');
}

export function useGetPartnerOrders() {
  return useList(`${PORTAL}/orders`, 'orders');
}

export function useGetPartnerSummary(enabled = true) {
  const { data, isLoading, error } = useSWR(
    enabled ? `${PORTAL}/summary` : null,
    fetcher,
    swrOptions
  );
  return useMemo(
    () => ({ summary: data, summaryLoading: isLoading, summaryError: error }),
    [data, error, isLoading]
  );
}

async function uploadImages(productId, files) {
  const news = (files || []).filter((f) => f instanceof File);
  if (!news.length) return;
  const specs = news.map((f) => ({ file_name: f.name, content_type: f.type, size: f.size }));
  const { data } = await axiosInstance.post(
    `${PORTAL}/products/${productId}/images/presign`,
    specs
  );
  await Promise.all(
    news.map(async (file) => {
      try {
        const res = await uploadFileToS3(file, data.urls[file.name]);
        if (!res.ok) throw new UploadError('http', res.status);
      } catch (error) {
        if (error instanceof UploadError) error.fileNames = [file.name];
        throw error;
      }
    })
  );
  await axiosInstance.post(
    `${PORTAL}/products/${productId}/images`,
    news.map((f) => f.name)
  );
}

// `images`: lo que quedó en el formulario (URLs existentes + File nuevos). Las URLs que faltan se borran.
// Si el producto se guardó pero una foto no subió, el error trae `product` (lo guardado) e `imageUploadFailed`:
// quien llama pasa a editar ese producto en vez de crear otro al reintentar.
export async function savePartnerProduct(productId, payload, images) {
  try {
    const res = productId
      ? await axiosInstance.put(`${PORTAL}/products/${productId}`, {
          ...payload,
          images: (images || []).filter((i) => typeof i === 'string'),
        })
      : await axiosInstance.post(`${PORTAL}/products`, payload);
    try {
      await uploadImages(res.data.id, images);
    } catch (error) {
      error.product = res.data;
      error.imageUploadFailed = true;
      throw error;
    }
    return res.data;
  } finally {
    // También si falla: un 409 de stock trae el valor actual y el formulario debe mostrarlo.
    await revalidateShop();
  }
}

export async function setPartnerProductPaused(productId, paused) {
  await axiosInstance.put(`${PORTAL}/products/${productId}`, { paused });
  await revalidateShop();
}

export async function deletePartnerProduct(productId) {
  await axiosInstance.delete(`${PORTAL}/products/${productId}`);
  await revalidateShop();
}

export async function setPartnerOrderStatus(orderId, status) {
  const res = await axiosInstance.put(`${PORTAL}/orders/${orderId}/status`, { status });
  await revalidateShop();
  return res.data;
}

// ---- jugador / miembro del club ----------------------------------------------------------------------------------

export function useGetBenefitPartners() {
  return useList(`${SHOP}/partners`, 'partners');
}

export function useGetBenefitProducts() {
  return useList(`${SHOP}/products`, 'items');
}

export function useGetMyBenefitOrders() {
  return useList(`${SHOP}/orders/mine`, 'orders');
}

export async function createBenefitOrder(body) {
  try {
    const res = await axiosInstance.post(`${SHOP}/orders`, body);
    return res.data;
  } finally {
    // También si falla (p. ej. 409 de stock): el catálogo y el límite de cantidad se ponen al día.
    await revalidateShop();
  }
}

// ---- admin del club ----------------------------------------------------------------------------------------------

export function useGetAllPartnerOrders() {
  return useList(`${SHOP}/admin/orders`, 'orders');
}

// Productos de todos los aliados con sus tres precios, para poner el precio al jugador.
export function useGetAdminPartnerProducts() {
  return useList(`${SHOP}/admin/products`, 'items');
}

// `clubPrice`: el que vio el admin; si el aliado lo cambió mientras tanto, el API responde 409.
export async function setPlayerPrice({ partnerId, product }, playerPrice) {
  try {
    await axiosInstance.put(`${SHOP}/admin/products/${partnerId}/${product.id}/price`, {
      playerPrice,
      clubPrice: product.clubPrice,
    });
  } finally {
    await revalidateShop();
  }
}

export function useGetPartnerSettlements() {
  return useList(`${SHOP}/admin/settlements`, 'settlements');
}
