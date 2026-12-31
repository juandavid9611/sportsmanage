import { lazy, Suspense } from 'react';
import { Outlet } from 'react-router-dom';

import { CONFIG } from 'src/config-global';
import { DashboardLayout } from 'src/layouts/dashboard';

import { LoadingScreen } from 'src/components/loading-screen';

import { AuthGuard } from 'src/auth/guard';
import { PartnerOnlyGuard } from 'src/auth/guard/partner-guards';

// ----------------------------------------------------------------------

const PartnerPortalHomePage = lazy(() => import('src/pages/partner-portal/home'));
const PartnerPortalLoginPage = lazy(() => import('src/pages/partner-portal/login'));

const layoutContent = (
  <DashboardLayout>
    <Suspense fallback={<LoadingScreen />}>
      <Outlet />
    </Suspense>
  </DashboardLayout>
);

const guarded = (
  <AuthGuard>
    <PartnerOnlyGuard>{layoutContent}</PartnerOnlyGuard>
  </AuthGuard>
);

// Portal de aliados (/aliados): mismo layout del dashboard, con su propio menú (ver layouts/dashboard/layout.jsx).
export const partnerPortalRoutes = [
  {
    path: 'aliados/login',
    element: (
      <Suspense fallback={<LoadingScreen />}>
        <PartnerPortalLoginPage />
      </Suspense>
    ),
  },
  {
    path: 'aliados',
    element: CONFIG.auth.skip ? layoutContent : guarded,
    children: [{ element: <PartnerPortalHomePage />, index: true }],
  },
];
