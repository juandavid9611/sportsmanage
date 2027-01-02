import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Chip from '@mui/material/Chip';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';

import { fDateTime } from 'src/utils/format-time';
import { isTrainingReviewer } from 'src/utils/training-session-access';
import { isDay, addDays, mondayOf, localDay } from 'src/utils/training-week';

import { DashboardContent } from 'src/layouts/dashboard';
import { useGetWeekInbox } from 'src/actions/microcycles';
import { useWorkspace } from 'src/workspace/workspace-provider';
import { useGetTrainingSettings } from 'src/actions/training-sessions';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';
import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';
import { CustomBreadcrumbs } from 'src/components/custom-breadcrumbs';

import { useTrail, weekHref } from '../use-trail';
import { PendingReviews } from '../pending-reviews';
import { WeekNavigator } from '../week/week-navigator';
import { TrainingSettingsDialog } from '../training-settings-dialog';

// ----------------------------------------------------------------------

const STATES = ['sent', 'missing', 'rejected', 'approved', 'not_due'];
const STATE_COLOR = { sent: 'warning', missing: 'error', rejected: 'info', approved: 'success', not_due: 'default' };

export function WeekInboxView() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { to } = useTrail();
  const { workspaces, selectedWorkspace, workspaceRole, selectWorkspace } = useWorkspace();
  const isReviewer = isTrainingReviewer(workspaceRole);

  const [params, setParams] = useSearchParams();
  const requested = params.get('date');
  const monday = mondayOf(isDay(requested) ? requested : localDay(Date.now()));
  const [filter, setFilter] = useState(null);

  const isAdmin = workspaceRole === 'admin';
  const [settingsOpen, setSettingsOpen] = useState(false);
  const { settings, settingsLoading, settingsError } = useGetTrainingSettings(selectedWorkspace, isAdmin);

  const { inbox, inboxLoading, inboxError } = useGetWeekInbox(
    isReviewer ? selectedWorkspace?.id : null,
    monday,
    addDays(monday, 6)
  );

  if (!selectedWorkspace || !workspaceRole) return <LoadingScreen />;
  if (!isReviewer) return <Navigate to={paths.dashboard.trainingSessions.week} replace />;

  const count = (state) => inbox.filter((row) => row.state === state).length;
  const rows = inbox
    .filter((row) => !filter || row.state === filter)
    .sort((a, b) => STATES.indexOf(a.state) - STATES.indexOf(b.state));

  const open = (row) => {
    // The week belongs to another of my categories: change to it first.
    if (row.workspaceId !== selectedWorkspace.id) {
      const target = workspaces.find((item) => item.id === row.workspaceId);
      if (target) selectWorkspace(target);
    }
    const href = weekHref(monday, row.week.id);
    const here = { name: t('training_inbox_title'), href: `${paths.dashboard.trainingSessions.inbox}?date=${monday}` };
    navigate(href, { state: to(href, here) });
  };

  return (
    <DashboardContent>
      <CustomBreadcrumbs
        heading={t('training_inbox_title')}
        links={[
          { name: t('label_dashboard'), href: paths.dashboard.root },
          { name: t('training_inbox_title') },
        ]}
        action={
          isAdmin && (
            <Button
              variant="soft"
              color="inherit"
              startIcon={<Iconify icon="solar:settings-bold" />}
              onClick={() => setSettingsOpen(true)}
              disabled={settingsLoading || !!settingsError}
            >
              {t('training_settings_button')}
            </Button>
          )
        }
        sx={{ mb: 3 }}
      />
      <PendingReviews />
      <Typography variant="h6" sx={{ mt: 5, mb: 2 }}>
        {t('planning_by_week')}
      </Typography>
      <WeekNavigator monday={monday} onChange={(date) => setParams(date ? { date } : {})} />

      <Stack direction="row" useFlexGap spacing={1} sx={{ mb: 3, flexWrap: 'wrap' }}>
        <Chip
          label={`${t('label_all')} (${inbox.length})`}
          variant={filter ? 'outlined' : 'filled'}
          onClick={() => setFilter(null)}
        />
        {STATES.filter(count).map((state) => (
          <Chip
            key={state}
            label={`${t(`training_inbox_${state}`)} (${count(state)})`}
            variant={filter === state ? 'filled' : 'outlined'}
            onClick={() => setFilter(filter === state ? null : state)}
          />
        ))}
      </Stack>

      {inboxLoading && <LoadingScreen />}
      {inboxError && <Alert severity="error">{t('training_week_load_error')}</Alert>}
      {!inboxLoading && !inboxError && !rows.length && (
        <EmptyContent filled title={t('training_inbox_empty')} sx={{ py: 10 }} />
      )}

      <Stack spacing={2}>
        {rows.map((row) => (
          <Card key={`${row.workspaceId}${row.coachId}${row.week?.id || ''}`} sx={{ p: 2 }}>
            <Stack direction={{ xs: 'column', sm: 'row' }} alignItems={{ sm: 'center' }} spacing={2}>
              <Box sx={{ flexGrow: 1 }}>
                <Typography variant="subtitle2">
                  {row.coachName || t('training_week_unknown_author')}
                </Typography>
                <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                  {[row.workspaceName, row.week && t('training_week_session_count', { count: row.week.sessionIds.length })]
                    .filter(Boolean)
                    .join(' · ')}
                </Typography>
                <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                  {row.week?.submittedAt
                    ? t('training_inbox_submitted_at', { date: fDateTime(row.week.submittedAt) })
                    : t('training_inbox_deadline', { date: fDateTime(row.deadline) })}
                </Typography>
              </Box>
              <Stack direction="row" spacing={1} alignItems="center">
                {row.late && <Label color="error">{t('training_week_late')}</Label>}
                <Label color={STATE_COLOR[row.state]}>{t(`training_inbox_${row.state}`)}</Label>
                {row.week && (
                  <Button
                    size="small"
                    variant={row.state === 'sent' ? 'contained' : 'soft'}
                    onClick={() => open(row)}
                  >
                    {t(row.state === 'sent' ? 'training_inbox_review' : 'training_week_open')}
                  </Button>
                )}
              </Stack>
            </Stack>
          </Card>
        ))}
      </Stack>

      {isAdmin && (
        <TrainingSettingsDialog
          open={settingsOpen}
          onClose={() => setSettingsOpen(false)}
          settings={settings}
          workspaceId={selectedWorkspace.id}
        />
      )}
    </DashboardContent>
  );
}
