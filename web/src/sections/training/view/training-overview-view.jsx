import { useTranslation } from 'react-i18next';
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';

import { addDays, mondayOf, localDay } from 'src/utils/training-week';
import { isTrainingReviewer } from 'src/utils/training-session-access';
import { recordedOf, complianceOf } from 'src/utils/training-overview';

import { DashboardContent } from 'src/layouts/dashboard';
import { useWorkspace } from 'src/workspace/workspace-provider';
import { useGetTrainingOverview } from 'src/actions/microcycles';

import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useTrail, weekHref } from '../use-trail';
import { CoachOverviewCard } from '../overview/coach-overview-card';

// ----------------------------------------------------------------------

const PERIODS = [4, 8, 12];

// For whoever reviews: how each coach of their categories is doing, in the last weeks up to this one.
export function TrainingOverviewView() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { links, to } = useTrail();
  const { workspaces, selectedWorkspace, workspaceRole, selectWorkspace } = useWorkspace();
  const isReviewer = isTrainingReviewer(workspaceRole);

  const [params, setParams] = useSearchParams();
  const count = PERIODS.find((value) => String(value) === params.get('weeks')) || PERIODS[0];
  const category = params.get('category') || '';
  const today = localDay(Date.now());
  const mondays = Array.from({ length: count }, (_, i) => addDays(mondayOf(today), 7 * (i + 1 - count)));

  const { overview, overviewLoading, overviewError } = useGetTrainingOverview(
    isReviewer ? selectedWorkspace?.id : null,
    mondays[0],
    addDays(mondays[count - 1], 6)
  );

  if (!selectedWorkspace || !workspaceRole) return <LoadingScreen />;
  if (!isReviewer) return <Navigate to={paths.dashboard.trainingSessions.week} replace />;

  const title = t('training_overview_title');
  const categories = [...new Map(overview.map((row) => [row.workspaceId, row.workspaceName]))];
  const shown = categories.some(([id]) => id === category) ? category : '';
  const rows = overview
    .filter((row) => !shown || row.workspaceId === shown)
    .sort((a, b) => a.workspaceName.localeCompare(b.workspaceName) || a.coachName.localeCompare(b.coachName));
  const active = rows.filter((row) => row.started || row.sessions.length);
  const waiting = rows.filter((row) => !active.includes(row));
  const compliance = complianceOf(rows);
  const recorded = recordedOf(rows, today);

  const change = (name, value) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value) next.set(name, value);
        else next.delete(name);
        return next;
      },
      { replace: true }
    );

  const openWeek = (row, week) => {
    // The week belongs to another of my categories: change to it first.
    if (row.workspaceId !== selectedWorkspace.id) {
      const target = workspaces.find((item) => item.id === row.workspaceId);
      if (target) selectWorkspace(target);
    }
    const href = weekHref(week.monday, week.weekId);
    const here = { name: title, href: `${paths.dashboard.trainingSessions.overview}?${params}` };
    navigate(href, { state: to(href, here) });
  };

  const figure = (label, value, detail) => (
    <Card sx={{ p: 2.5 }}>
      <Typography variant="body2" sx={{ color: 'text.secondary' }}>
        {t(label)}
      </Typography>
      <Typography variant="h3">{value}</Typography>
      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
        {detail}
      </Typography>
    </Card>
  );

  return (
    <DashboardContent maxWidth="xl">
      <CustomBreadcrumbs heading={title} links={links(title)} sx={{ mb: 3 }} />

      <Stack direction="row" useFlexGap spacing={2} sx={{ mb: 3, flexWrap: 'wrap' }}>
        <TextField
          select
          size="small"
          label={t('training_overview_period')}
          value={count}
          onChange={(event) => change('weeks', event.target.value)}
          sx={{ width: 200 }}
        >
          {PERIODS.map((value) => (
            <MenuItem key={value} value={value}>
              {t('training_overview_last_weeks', { count: value })}
            </MenuItem>
          ))}
        </TextField>
        {categories.length > 1 && (
          <TextField
            select
            size="small"
            label={t('training_overview_category')}
            value={shown}
            onChange={(event) => change('category', event.target.value)}
            InputLabelProps={{ shrink: true }}
            SelectProps={{ displayEmpty: true }}
            sx={{ width: 220 }}
          >
            <MenuItem value="">{t('training_overview_all_categories')}</MenuItem>
            {categories.map(([id, name]) => (
              <MenuItem key={id} value={id}>
                {name}
              </MenuItem>
            ))}
          </TextField>
        )}
      </Stack>

      {overviewLoading && <LoadingScreen />}
      {overviewError && <Alert severity="error">{t('training_overview_error')}</Alert>}
      {!overviewLoading && !overviewError && !rows.length && (
        <EmptyContent filled title={t('training_overview_empty')} sx={{ py: 10 }} />
      )}

      {rows.length > 0 && (
        <Stack spacing={3}>
          <Box sx={{ gap: 2, display: 'grid', gridTemplateColumns: { xs: 'repeat(2, 1fr)', md: 'repeat(4, 1fr)' } }}>
            {figure(
              'training_overview_on_time',
              `${compliance.onTime}/${compliance.total}`,
              t('training_overview_on_time_hint', { count: compliance.late })
            )}
            {figure('training_overview_missing', compliance.missing, t('training_overview_missing_hint'))}
            {figure('training_overview_pending', compliance.pending, t('training_overview_pending_hint'))}
            {figure(
              'training_overview_recorded',
              `${recorded.count}/${recorded.total}`,
              t('training_overview_recorded_hint')
            )}
          </Box>

          {active.map((row) => (
            <CoachOverviewCard
              key={`${row.workspaceId}${row.coachId}`}
              row={row}
              mondays={mondays}
              onWeek={(week) => openWeek(row, week)}
            />
          ))}

          {waiting.length > 0 && (
            <Alert severity="info">
              {t('training_overview_waiting', {
                names: waiting.map((row) => `${row.coachName || '—'} (${row.workspaceName})`).join(', '),
              })}
            </Alert>
          )}
        </Stack>
      )}
    </DashboardContent>
  );
}
