import { lazy, Suspense } from 'react';
import { Outlet, Navigate } from 'react-router-dom';

import { paths } from 'src/routes/paths';

import { CONFIG } from 'src/config-global';
import { DashboardLayout } from 'src/layouts/dashboard';

import { LoadingScreen } from 'src/components/loading-screen';

import { AuthGuard } from 'src/auth/guard';
import { ClubOnlyGuard } from 'src/auth/guard/club-only-guard';
import { AdminOnlyGuard } from 'src/auth/guard/admin-only-guard';
import { PartnerRedirectGuard } from 'src/auth/guard/partner-guards';
import { ClubFinanceGuard } from 'src/auth/guard/club-finance-guard';
import { TournamentOnlyGuard } from 'src/auth/guard/tournament-only-guard';

// ----------------------------------------------------------------------

const IndexPage = lazy(() => import('src/pages/dashboard'));
const CalendarPage = lazy(() => import('src/pages/dashboard/calendar'));
// Analytics
const OverviewAnalyticsPage = lazy(() => import('src/pages/dashboard/analytics'));
const TopAnalyticsPage = lazy(() => import('src/pages/dashboard/analytics/top'));
const LateArrivesAnalyticsPage = lazy(() => import('src/pages/dashboard/analytics/late-arrives'));
// Club Tournaments (Torneos del Club)
const ClubTournamentsPage = lazy(() => import('src/pages/dashboard/club-tournaments'));
const CareerPage = lazy(() => import('src/pages/dashboard/career'));
const CareerUserPage = lazy(() => import('src/pages/dashboard/career/user'));
// Invoice
const InvoiceListPage = lazy(() => import('src/pages/dashboard/invoice/list'));
const InvoiceCreatePage = lazy(() => import('src/pages/dashboard/invoice/new'));
const InvoiceEditPage = lazy(() => import('src/pages/dashboard/invoice/edit'));
const UserInvoiceListPage = lazy(() => import('src/pages/dashboard/invoice/user-list'));
// User
const UserListPage = lazy(() => import('src/pages/dashboard/user/list'));
const UserEditPage = lazy(() => import('src/pages/dashboard/user/edit'));
const OwnUserEditPage = lazy(() => import('src/pages/dashboard/user/own-edit'));
const MyPlayerCardPage = lazy(() => import('src/pages/dashboard/player-card'));
// Club events
const ClubEventDetailsPage = lazy(() => import('src/pages/dashboard/club-event/details'));
const ClubEventListPage = lazy(() => import('src/pages/dashboard/club-event/list'));
const ClubEventCreatePage = lazy(() => import('src/pages/dashboard/club-event/new'));
const ClubEventEditPage = lazy(() => import('src/pages/dashboard/club-event/edit'));
// Product
const ProductDetailsPage = lazy(() => import('src/pages/dashboard/product/details'));
const ProductListPage = lazy(() => import('src/pages/dashboard/product/list'));
const ProductCreatePage = lazy(() => import('src/pages/dashboard/product/new'));
const ProductEditPage = lazy(() => import('src/pages/dashboard/product/edit'));
// Shop
const ProductShopListPage = lazy(() => import('src/pages/dashboard/shop/list'));
const ProductShopDetailsPage = lazy(() => import('src/pages/dashboard/shop/details'));
const ProductShopCheckoutPage = lazy(() => import('src/pages/dashboard/shop/checkout'));
// Order
const OrderListPage = lazy(() => import('src/pages/dashboard/order/list'));
const OrderDetailsPage = lazy(() => import('src/pages/dashboard/order/details'));
// File manager
const FileManagerPage = lazy(() => import('src/pages/dashboard/file-manager'));
// Attendance
const AttendancePage = lazy(() => import('src/pages/dashboard/attendance'));
const VotationCreatePage = lazy(() => import('src/pages/dashboard/attendance/votation/new'));
const VotationDetailPage = lazy(() => import('src/pages/dashboard/attendance/votation/detail'));
// Votaciones
const VotacionesPage = lazy(() => import('src/pages/dashboard/votaciones/index'));
const VotacionesNewPage = lazy(() => import('src/pages/dashboard/votaciones/new'));
const VotacionesDetailPage = lazy(() => import('src/pages/dashboard/votaciones/detail'));
// Guide
const GuidePage = lazy(() => import('src/pages/dashboard/guide'));
// Tournament
const TournamentListPage = lazy(() => import('src/pages/dashboard/tournament/list'));
const TournamentCreatePage = lazy(() => import('src/pages/dashboard/tournament/new'));
const TournamentDetailsPage = lazy(() => import('src/pages/dashboard/tournament/details'));
const TournamentEditPage = lazy(() => import('src/pages/dashboard/tournament/edit'));
const TournamentMatchDetailPage = lazy(() => import('src/pages/dashboard/tournament/match-detail'));
// Team Owner
const TeamOwnerPage = lazy(() => import('src/pages/team-owner'));
// Aliados (gestión del admin)
const PartnerListPage = lazy(() => import('src/pages/dashboard/partners/list'));
const PartnerOrdersAdminPage = lazy(() => import('src/pages/dashboard/partners/orders'));
const PartnerPricesPage = lazy(() => import('src/pages/dashboard/partners/prices'));
const PartnerSettlementsPage = lazy(() => import('src/pages/dashboard/partners/settlements'));
const BenefitsMyOrdersPage = lazy(() => import('src/pages/dashboard/benefits/my-orders'));
// Training Sessions
const TrainingSessionListPage = lazy(() => import('src/pages/dashboard/training-sessions/list'));
const TrainingWeekInboxPage = lazy(() => import('src/pages/dashboard/training-sessions/week-inbox'));
const TrainingOverviewPage = lazy(() => import('src/pages/dashboard/training-sessions/overview'));
const TrainingWeekPage = lazy(() => import('src/pages/dashboard/training-sessions/week'));
const TrainingSeasonPage = lazy(() => import('src/pages/dashboard/training-sessions/season'));
const TrainingSeasonNewPage = lazy(() => import('src/pages/dashboard/training-sessions/season-new'));
const TrainingSeasonEditPage = lazy(() => import('src/pages/dashboard/training-sessions/season-edit'));
const TrainingMesocyclePage = lazy(() => import('src/pages/dashboard/training-sessions/mesocycle'));
const TrainingLibraryPage = lazy(() => import('src/pages/dashboard/training-sessions/library'));
const TrainingTaskNewPage = lazy(() => import('src/pages/dashboard/training-sessions/task-new'));
const TrainingTaskEditPage = lazy(() => import('src/pages/dashboard/training-sessions/task-edit'));
const TrainingTaskPage = lazy(() => import('src/pages/dashboard/training-sessions/task'));
const TrainingSessionNewPage = lazy(() => import('src/pages/dashboard/training-sessions/new'));
const TrainingSessionEditPage = lazy(() => import('src/pages/dashboard/training-sessions/edit'));
const TrainingSessionFieldPage = lazy(() => import('src/pages/dashboard/training-sessions/field'));
const TrainingSessionDetailsPage = lazy(
  () => import('src/pages/dashboard/training-sessions/details')
);
const FinanzasListPage = lazy(() => import('src/pages/dashboard/finanzas/list'));
const FinanzasNewPage = lazy(() => import('src/pages/dashboard/finanzas/new'));
const FinanzasEditPage = lazy(() => import('src/pages/dashboard/finanzas/edit'));
const FinanzasDetailsPage = lazy(() => import('src/pages/dashboard/finanzas/details'));
const FinanzasAccountsPage = lazy(() => import('src/pages/dashboard/finanzas/accounts'));
const FinanzasIncomesPage = lazy(() => import('src/pages/dashboard/finanzas/incomes'));
const FinanzasMovementsPage = lazy(() => import('src/pages/dashboard/finanzas/movements'));
const FinanzasSummaryPage = lazy(() => import('src/pages/dashboard/finanzas/summary'));
const FinanzasBudgetPage = lazy(() => import('src/pages/dashboard/finanzas/budget'));
const FinanzasTournamentsPage = lazy(() => import('src/pages/dashboard/finanzas/tournaments'));
const FinanzasTournamentPage = lazy(
  () => import('src/pages/dashboard/finanzas/tournament-details')
);
// ----------------------------------------------------------------------

const layoutContent = (
  <PartnerRedirectGuard>
    <DashboardLayout>
      <Suspense fallback={<LoadingScreen />}>
        <Outlet />
      </Suspense>
    </DashboardLayout>
  </PartnerRedirectGuard>
);

export const dashboardRoutes = [
  {
    path: 'dashboard',
    element: CONFIG.auth.skip ? <>{layoutContent}</> : <AuthGuard>{layoutContent}</AuthGuard>,
    children: [
      { element: <IndexPage />, index: true },
      {
        path: 'analytics',
        children: [
          { element: <OverviewAnalyticsPage />, index: true },
          { path: 'top', element: <TopAnalyticsPage /> },
          { path: 'late-arrives', element: <LateArrivesAnalyticsPage /> },
        ],
      },
      {
        path: 'club-tournaments',
        element: (
          <ClubOnlyGuard>
            <ClubTournamentsPage />
          </ClubOnlyGuard>
        ),
      },
      {
        path: 'career',
        children: [
          {
            index: true,
            element: (
              <ClubOnlyGuard>
                <CareerPage />
              </ClubOnlyGuard>
            ),
          },
          {
            path: ':userId',
            element: (
              <ClubOnlyGuard>
                <CareerUserPage />
              </ClubOnlyGuard>
            ),
          },
        ],
      },
      { path: 'calendar', element: <CalendarPage /> },
      {
        path: 'invoice',
        children: [
          // La lista de cobros del admin (editar, borrar, revisar comprobantes); el jugador usa 'user-list'.
          // Solo el menú de admin enlaza aquí, así que se protege igual que el resto de pantallas de admin.
          {
            element: (
              <AdminOnlyGuard>
                <InvoiceListPage />
              </AdminOnlyGuard>
            ),
            index: true,
          },
          {
            path: 'list',
            element: (
              <AdminOnlyGuard>
                <InvoiceListPage />
              </AdminOnlyGuard>
            ),
          },
          { path: ':id/edit', element: <InvoiceEditPage /> },
          { path: 'new', element: <InvoiceCreatePage /> },
          { path: 'user-list', element: <UserInvoiceListPage /> },
        ],
      },
      {
        path: 'user',
        children: [
          { element: <UserListPage />, index: true },
          { path: 'list', element: <UserListPage /> },
          { path: ':id/edit', element: <UserEditPage /> },
          { path: ':id/own-edit', element: <OwnUserEditPage /> },
        ],
      },
      { path: 'carnet', element: <MyPlayerCardPage /> },
      {
        path: 'events',
        children: [
          { element: <ClubEventListPage />, index: true },
          { path: 'new', element: <ClubEventCreatePage /> },
          { path: ':id', element: <ClubEventDetailsPage /> },
          { path: ':id/edit', element: <ClubEventEditPage /> },
        ],
      },
      {
        path: 'product',
        element: (
          <AdminOnlyGuard>
            <Outlet />
          </AdminOnlyGuard>
        ),
        children: [
          { element: <ProductListPage />, index: true },
          { path: 'list', element: <ProductListPage /> },
          { path: ':id', element: <ProductDetailsPage /> },
          { path: 'new', element: <ProductCreatePage /> },
          { path: ':id/edit', element: <ProductEditPage /> },
        ],
      },
      {
        path: 'shop',
        children: [
          { element: <ProductShopListPage />, index: true },
          { path: 'list', element: <ProductShopListPage /> },
          { path: ':id', element: <ProductShopDetailsPage /> },
          { path: 'checkout', element: <ProductShopCheckoutPage /> },
        ],
      },
      {
        path: 'order',
        element: (
          <AdminOnlyGuard>
            <Outlet />
          </AdminOnlyGuard>
        ),
        children: [
          { element: <OrderListPage />, index: true },
          { path: 'list', element: <OrderListPage /> },
          { path: ':id', element: <OrderDetailsPage /> },
        ],
      },
      {
        path: 'attendance',
        children: [
          { element: <AttendancePage />, index: true },
          { path: 'votation/new', element: <VotationCreatePage /> },
          { path: 'votation/:votationId', element: <VotationDetailPage /> },
        ],
      },
      {
        path: 'votaciones',
        children: [
          { element: <VotacionesPage />, index: true },
          { path: 'new', element: <VotacionesNewPage /> },
          { path: ':votationId', element: <VotacionesDetailPage /> },
        ],
      },
      { path: 'file-manager', element: <FileManagerPage /> },
      { path: 'guide', element: <GuidePage /> },
      {
        path: 'tournament',
        element: (
          <TournamentOnlyGuard>
            <Outlet />
          </TournamentOnlyGuard>
        ),
        children: [
          { element: <TournamentListPage />, index: true },
          { path: 'list', element: <TournamentListPage /> },
          { path: 'new', element: <TournamentCreatePage /> },
          { path: ':id', element: <TournamentDetailsPage /> },
          { path: ':id/edit', element: <TournamentEditPage /> },
          { path: ':id/matches/:matchId', element: <TournamentMatchDetailPage /> },
        ],
      },
      { path: 'team-owner', element: <TeamOwnerPage /> },
      {
        path: 'aliados',
        element: (
          <ClubOnlyGuard>
            <AdminOnlyGuard>
              <Outlet />
            </AdminOnlyGuard>
          </ClubOnlyGuard>
        ),
        children: [
          { element: <PartnerListPage />, index: true },
          { path: 'precios', element: <PartnerPricesPage /> },
          { path: 'pedidos', element: <PartnerOrdersAdminPage /> },
          { path: 'cuentas', element: <PartnerSettlementsPage /> },
        ],
      },
      {
        path: 'beneficios',
        element: (
          <ClubOnlyGuard>
            <Outlet />
          </ClubOnlyGuard>
        ),
        children: [
          // Los productos de aliados viven en la Tienda; aquí solo quedan los pedidos del jugador.
          { element: <Navigate to={paths.dashboard.shop.root} replace />, index: true },
          { path: 'mis-pedidos', element: <BenefitsMyOrdersPage /> },
        ],
      },
      {
        path: 'training-sessions',
        element: (
          <ClubOnlyGuard>
            <Outlet />
          </ClubOnlyGuard>
        ),
        children: [
          { element: <TrainingSessionListPage />, index: true },
          { path: 'week', element: <TrainingWeekPage /> },
          { path: 'inbox', element: <TrainingWeekInboxPage /> },
          { path: 'overview', element: <TrainingOverviewPage /> },
          { path: 'season', element: <TrainingSeasonPage /> },
          { path: 'season/new', element: <TrainingSeasonNewPage /> },
          { path: 'season/:id', element: <TrainingSeasonPage /> },
          { path: 'season/:id/edit', element: <TrainingSeasonEditPage /> },
          { path: 'season/:id/mesocycles/:mesocycleId', element: <TrainingMesocyclePage /> },
          { path: 'library', element: <TrainingLibraryPage /> },
          { path: 'library/new', element: <TrainingTaskNewPage /> },
          { path: 'library/:id', element: <TrainingTaskPage /> },
          { path: 'library/:id/edit', element: <TrainingTaskEditPage /> },
          { path: 'new', element: <TrainingSessionNewPage /> },
          { path: ':id', element: <TrainingSessionDetailsPage /> },
          { path: ':id/edit', element: <TrainingSessionEditPage /> },
          { path: ':id/field', element: <TrainingSessionFieldPage /> },
        ],
      },
      {
        path: 'finanzas',
        // La plata de todo el club, no un cobro individual como en Pagos: entra quien sea admin
        // de al menos una categoría del club, y ve lo mismo en cualquier categoría (2026-11-18).
        element: (
          <ClubOnlyGuard>
            <ClubFinanceGuard>
              <Outlet />
            </ClubFinanceGuard>
          </ClubOnlyGuard>
        ),
        children: [
          { element: <FinanzasListPage />, index: true },
          { path: 'new', element: <FinanzasNewPage /> },
          { path: 'accounts', element: <FinanzasAccountsPage /> },
          { path: 'ingresos', element: <FinanzasIncomesPage /> },
          { path: 'movimientos', element: <FinanzasMovementsPage /> },
          { path: 'summary', element: <FinanzasSummaryPage /> },
          { path: 'budget', element: <FinanzasBudgetPage /> },
          { path: 'torneos', element: <FinanzasTournamentsPage /> },
          { path: 'torneos/:id', element: <FinanzasTournamentPage /> },
          { path: ':id', element: <FinanzasDetailsPage /> },
          { path: ':id/edit', element: <FinanzasEditPage /> },
        ],
      },
    ],
  },
];
