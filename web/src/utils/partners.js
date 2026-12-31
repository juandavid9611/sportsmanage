// Aliados (empresas con convenio con el club): reglas puras compartidas por el portal y la gestión del admin.
// Los textos son claves de i18n (locales/langs/*/common.json): quien los muestra los pasa por t().
// Los roles de aliado están fuera de la jerarquía admin > coach > user: el API solo los deja pasar donde los nombra.

export const PARTNER_ROLES = ['aliado_comercial', 'aliado_salud'];

export const PARTNER_PORTAL_ROOT = '/aliados';

export const PARTNER_TYPES = [
  {
    value: 'comercial',
    label: 'partner_type_comercial',
    description: 'partner_type_comercial_desc',
  },
  {
    value: 'salud',
    label: 'partner_type_salud',
    description: 'partner_type_salud_desc',
  },
];

export function isPartnerRole(role) {
  return PARTNER_ROLES.includes(role);
}

// El rol del usuario en el club activo (las membresías mandan; `user.role` de Cognito es solo un respaldo).
export function activeRoleOf(user) {
  return user?.accountsRoles?.[user?.activeAccountId] ?? user?.role;
}

export function isPartnerUser(user) {
  return isPartnerRole(activeRoleOf(user));
}

export function partnerTypeLabel(type) {
  return PARTNER_TYPES.find((option) => option.value === type)?.label ?? type ?? '';
}

export function linkStatusChip(status) {
  return status === 'active'
    ? { label: 'partner_link_active', color: 'success' }
    : { label: 'partner_link_disabled', color: 'default' };
}

export function userStatusChip(status) {
  return status === 'active'
    ? { label: 'partner_user_active', color: 'success' }
    : { label: 'partner_user_disabled', color: 'default' };
}

export function invitationStatusChip(status) {
  if (status === 'pending') return { label: 'partner_invitation_pending', color: 'warning' };
  if (status === 'expired') return { label: 'partner_invitation_expired', color: 'error' };
  return { label: status, color: 'default' };
}

// Texto para compartir la invitación por WhatsApp o correo mientras no haya plantilla de correo.
export function invitationShareText(t, { partnerName, clubName, url }) {
  return clubName
    ? t('partner_invite_share_club', { partnerName, clubName, url })
    : t('partner_invite_share', { partnerName, url });
}

// A dónde lleva el login del portal: el inicio de sesión de siempre, que vuelve a /aliados y se presenta como portal.
export function partnerLoginHref(signInPath) {
  const params = new URLSearchParams({ returnTo: PARTNER_PORTAL_ROOT, portal: 'aliados' });
  return `${signInPath}?${params.toString()}`;
}
