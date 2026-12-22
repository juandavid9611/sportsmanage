import { useMemo } from 'react';
import useSWR, { mutate } from 'swr';

import axiosInstance, { fetcher, endpoints } from 'src/utils/axios';

// Aliados: lo que el admin del club gestiona (/partners) y lo que ve el propio aliado (/partner-portal).

const URL = endpoints.partners;

const swrOptions = { revalidateOnFocus: false };

function revalidatePartners() {
  return mutate((key) => typeof key === 'string' && key.startsWith(URL));
}

// Cada escritura devuelve el aliado actualizado; se refresca la lista para que la vista quede al día.
async function write(request) {
  const res = await request;
  await revalidatePartners();
  return res.data;
}

export function useGetPartners() {
  const { data, isLoading, error } = useSWR(URL, fetcher, swrOptions);

  return useMemo(
    () => ({
      partners: data || [],
      partnersLoading: isLoading,
      partnersError: error,
      partnersEmpty: !isLoading && !data?.length,
    }),
    [data, error, isLoading]
  );
}

export function createPartner(body) {
  return write(axiosInstance.post(URL, body));
}

export function updatePartner(partnerId, body) {
  return write(axiosInstance.put(`${URL}/${partnerId}`, body));
}

export function setPartnerLinkStatus(partnerId, status) {
  return write(axiosInstance.put(`${URL}/${partnerId}/link`, { status }));
}

export function invitePartnerUser(partnerId, email) {
  return write(axiosInstance.post(`${URL}/${partnerId}/invitations`, { email }));
}

export function resendPartnerInvitation(partnerId, invitationId) {
  return write(axiosInstance.post(`${URL}/${partnerId}/invitations/${invitationId}/resend`));
}

export function revokePartnerInvitation(partnerId, invitationId) {
  return write(axiosInstance.delete(`${URL}/${partnerId}/invitations/${invitationId}`));
}

export function setPartnerUserStatus(partnerId, userId, active) {
  return write(axiosInstance.put(`${URL}/${partnerId}/users/${userId}/status`, { active }));
}

// ── Portal del aliado ─────────────────────────────────────────────────

export function useGetPartnerPortalMe(enabled = true) {
  const { data, isLoading, error } = useSWR(
    enabled ? `${endpoints.partnerPortal}/me` : null,
    fetcher,
    swrOptions
  );

  return useMemo(
    () => ({ portal: data, portalLoading: isLoading, portalError: error }),
    [data, error, isLoading]
  );
}
