import { Navigate } from 'react-router-dom';

import { paths } from 'src/routes/paths';

import { isPartnerUser } from 'src/utils/partners';

import { useAuthContext } from 'src/auth/hooks';

// ----------------------------------------------------------------------

// Los usuarios de un aliado no usan el dashboard del club: van siempre a su portal. El API ya les niega los datos
// del club; esto solo evita que vean pantallas vacías o con errores.
export function PartnerRedirectGuard({ children }) {
  const { user } = useAuthContext();

  if (isPartnerUser(user)) {
    return <Navigate to={paths.partnerPortal.root} replace />;
  }

  return <>{children}</>;
}

// El portal de aliados es solo para usuarios de un aliado en el club activo.
export function PartnerOnlyGuard({ children }) {
  const { user } = useAuthContext();

  if (!isPartnerUser(user)) {
    return <Navigate to={paths.dashboard.root} replace />;
  }

  return <>{children}</>;
}
