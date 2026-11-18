import { Navigate } from 'react-router-dom';

import { paths } from 'src/routes/paths';

import { LoadingScreen } from 'src/components/loading-screen';

import { useClubFinance } from 'src/sections/finanzas/use-club-finance';

// ----------------------------------------------------------------------

// Finanzas es del club: entra quien sea admin de AL MENOS UNA categoría del club (mismo criterio
// que la API, `ClubFinanceAdminChecker`), sin importar la categoría seleccionada. El resto vuelve
// al inicio en vez de ver una pantalla que la API respondería con 403.
export function ClubFinanceGuard({ children }) {
  const { isFinanceAdmin, financeAccessLoading } = useClubFinance();

  if (financeAccessLoading) return <LoadingScreen />;

  if (!isFinanceAdmin) {
    return <Navigate to={paths.dashboard.root} replace />;
  }

  return <>{children}</>;
}
