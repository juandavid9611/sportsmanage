import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';

import { useGetInsights } from 'src/actions/insights';
import { DashboardContent } from 'src/layouts/dashboard';
import { useWorkspace } from 'src/workspace/workspace-provider';

import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { ALL_CATEGORIES } from 'src/sections/finanzas/club-finance';

import { useScopeKind } from '../use-scope-kind';
import { useInsightCards } from '../use-insight-cards';
import { scopeLayout, categoryOptions } from '../insight-cards';
import { AreaLinks, AreaFilters, PreviewBanner, InsightCardGrid } from '../components';

// ----------------------------------------------------------------------
// Panel deportivo (plan 3.1): training and competitive cards for the caller's scope (server-decided:
// player = self, coach = their workspaces, admin = club). The category filter shows only for a team scope.

export function SportsPanelView() {
  const { t } = useTranslation();
  const { workspaces, allWorkspaces } = useWorkspace();

  const [days, setDays] = useState(90);
  const [category, setCategory] = useState(ALL_CATEGORIES);
  const workspaceId = category === ALL_CATEGORIES ? undefined : category;

  const training = useGetInsights('training', { days, workspaceId });
  const competitive = useGetInsights('competitive', { days, workspaceId });
  const trainingCards = useInsightCards(training.insights);
  const competitiveCards = useInsightCards(competitive.insights);

  const scopeKind = useScopeKind(training.insights, competitive.insights);
  const isTeam = scopeLayout({ kind: scopeKind }) === 'team';
  const categories = categoryOptions({ kind: scopeKind }, { workspaces, allWorkspaces });

  const links = [
    { key: 'attendance', label: t('nav_attendance'), href: paths.dashboard.attendance.root },
    {
      key: 'training_sessions',
      label: t('label_training_sessions'),
      href: paths.dashboard.trainingSessions.root,
    },
    { key: 'competition', label: t('nav_competition'), href: paths.dashboard.areas.competition },
    { key: 'votes', label: t('nav_votes'), href: paths.dashboard.votaciones.root },
  ];

  return (
    <DashboardContent maxWidth={false}>
      <CustomBreadcrumbs
        heading={t('nav_area_sports')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('nav_sports_panel') },
        ]}
        sx={{ mb: { xs: 3, md: 4 } }}
      />

      <PreviewBanner />

      <AreaFilters
        days={days}
        onDaysChange={setDays}
        category={category}
        categories={categories}
        onCategoryChange={isTeam && categories.length > 0 ? setCategory : undefined}
      />

      <AreaLinks links={links} />

      <Stack spacing={5}>
        <Stack spacing={2}>
          <Typography variant="h6">{t('nav_training')}</Typography>
          <InsightCardGrid
            cards={trainingCards}
            loading={training.insightsLoading}
            error={training.insightsError}
            status={training.insightsStatus}
            onRetry={training.insightsRetry}
            retrying={training.insightsValidating}
          />
        </Stack>

        <Stack spacing={2}>
          <Typography variant="h6">{t('nav_competition')}</Typography>
          <InsightCardGrid
            cards={competitiveCards}
            loading={competitive.insightsLoading}
            error={competitive.insightsError}
            status={competitive.insightsStatus}
            onRetry={competitive.insightsRetry}
            retrying={competitive.insightsValidating}
          />
        </Stack>
      </Stack>
    </DashboardContent>
  );
}
