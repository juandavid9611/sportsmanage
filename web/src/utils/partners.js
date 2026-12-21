// Aliados (empresas con convenio con el club): reglas puras compartidas por el portal y la gestión del admin.
// Los roles de aliado están fuera de la jerarquía admin > coach > user: el API solo los deja pasar donde los nombra.

export const PARTNER_ROLES = ['aliado_comercial', 'aliado_salud'];

export const PARTNER_PORTAL_ROOT = '/aliados';

export const PARTNER_TYPES = [
  {
    value: 'comercial',
    label: 'Comercial',
    description: 'Tienda, productos o descuentos para el club',
  },
  {
    value: 'salud',
    label: 'Salud',
    description: 'Fisioterapia o atención médica de jugadores remitidos',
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
    ? { label: 'Activo', color: 'success' }
    : { label: 'Desactivado', color: 'default' };
}

export function userStatusChip(status) {
  return status === 'active'
    ? { label: 'Con acceso', color: 'success' }
    : { label: 'Sin acceso', color: 'default' };
}

export function invitationStatusChip(status) {
  if (status === 'pending') return { label: 'Pendiente', color: 'warning' };
  if (status === 'expired') return { label: 'Vencida', color: 'error' };
  return { label: status, color: 'default' };
}

// Texto para compartir la invitación por WhatsApp o correo mientras no haya plantilla de correo.
export function invitationShareText({ partnerName, clubName, url }) {
  const club = clubName ? ` con ${clubName}` : '';
  return `Hola, te invitamos al portal de aliados de SportsManage como parte de ${partnerName}${club}. Crea tu contraseña aquí: ${url}`;
}

// A dónde lleva el login del portal: el inicio de sesión de siempre, que vuelve a /aliados y se presenta como portal.
export function partnerLoginHref(signInPath) {
  const params = new URLSearchParams({ returnTo: PARTNER_PORTAL_ROOT, portal: 'aliados' });
  return `${signInPath}?${params.toString()}`;
}
