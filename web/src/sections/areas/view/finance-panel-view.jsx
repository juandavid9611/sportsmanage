import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Alert from '@mui/material/Alert';

import { paths } from 'src/routes/paths';

import { useGetInsights } from 'src/actions/insights';
import { DashboardContent } from 'src/layouts/dashboard';
import { useWorkspace } from 'src/workspace/workspace-provider';

import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { ALL_CATEGORIES } from 'src/sections/finanzas/club-finance';
import { useClubFinance } from 'src/sections/finanzas/use-club-finance';

import { useAuthContext } from 'src/auth/hooks';

import { useScopeKind } from '../use-scope-kind';
import { useInsightCards } from '../use-insight-cards';
import { financeScope, currentPeriod, categoryOptions } from '../insight-cards';
import { AreaLinks, AreaFilters, PreviewBanner, InsightCardGrid } from '../components';

// ----------------------------------------------------------------------
// Panel financiero (plan 3.4): `GET /insights/financial?period=YYYY-MM[&workspace_id=]`. The server scopes
// it: a finance admin gets the club's cards (`account`), everyone else their own charges (`self`). The
// category filter shows only for `account`; with a category the club-wide cards are omitted (D11).
// Until A1 is deployed the API answers 404: the page shows the "not available" state.

export function FinancePanelView() {
  const { t } = useTranslation();
  const { user } = useAuthContext();
  const { workspaces, allWorkspaces } = useWorkspace();
  const { isFinanceAdmin } = useClubFinance();

  const [period, setPeriod] = useState(() => currentPeriod());
  const [category, setCategory] = useState(ALL_CATEGORIES);
  const workspaceId = category === ALL_CATEGORIES ? undefined : category;

  const { insights, insightsLoading, insightsError, insightsStatus, insightsRetry, insightsValidating } =
    useGetInsights(
    'financial',
    { period, workspaceId }
  );
  const cards = useInsightCards(insights);

  // Real A1 scope: 'self' | 'account' (remembered while a narrowed request loads or fails).
  const scopeKind = useScopeKind(insights);
  const categories = scopeKind === 'account' ? categoryOptions({ kind: 'account' }, { workspaces, allWorkspaces }) : [];

  // Same account-role rule as AdminOnlyGuard (Pagos totales).
  const isAccountAdmin = (user?.accountsRoles?.[user?.activeAccountId] ?? user?.role) === 'admin';

  const links = [
    { key: 'payments', label: t('payments'), href: paths.dashboard.user.invoice.invoiceList },
    ...(isAccountAdmin
      ? [
          {
            key: 'total_payments',
            label: t('nav_total_payments'),
            href: paths.dashboard.admin.invoice.root,
          },
        ]
      : []),
    ...(isFinanceAdmin
      ? [
          { key: 'expenses', label: t('label_expenses'), href: paths.dashboard.finanzas.root },
          { key: 'budget', label: t('label_budget'), href: paths.dashboard.finanzas.budget },
          {
            key: 'summary',
            label: t('label_finanzas_summary'),
            href: paths.dashboard.finanzas.summary,
          },
        ]
      : []),
  ];

  return (
    <DashboardContent maxWidth={false}>
      <CustomBreadcrumbs
        heading={t('nav_area_finance')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('nav_finance_panel') },
        ]}
        sx={{ mb: { xs: 3, md: 4 } }}
      />

      <PreviewBanner />

      <AreaFilters
        period={period}
        onPeriodChange={setPeriod}
        category={category}
        categories={categories}
        onCategoryChange={categories.length > 0 ? setCategory : undefined}
      />

      <AreaLinks links={links} />

      {financeScope(insights).clubWideOmitted && (
        <Alert severity="info" sx={{ mb: 3 }}>
          {t('insight_club_wide_omitted')}
        </Alert>
      )}

      <InsightCardGrid
        cards={cards}
        loading={insightsLoading}
        error={insightsError}
        status={insightsStatus}
        onRetry={insightsRetry}
        retrying={insightsValidating}
      />
    </DashboardContent>
  );
}
