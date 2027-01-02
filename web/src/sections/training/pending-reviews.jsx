import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';

import { fDate, fDateTime, fDateRangeShortLabel } from 'src/utils/format-time';

import { useGetUsers } from 'src/actions/user';
import { useWorkspace } from 'src/workspace/workspace-provider';

import { Label } from 'src/components/label';
import { EmptyContent } from 'src/components/empty-content';
import { LoadingScreen } from 'src/components/loading-screen';

import { noon } from './season/season-options';
import { useTrail, weekHref } from './use-trail';
import { usePendingReviews } from './use-pending-reviews';

// ----------------------------------------------------------------------

const routes = paths.dashboard.trainingSessions;

const KIND = {
  season: { label: 'season_macrocycle', color: 'primary' },
  mesocycle: { label: 'season_mesocycle', color: 'info' },
  week: { label: 'training_tab_week', color: 'success' },
  session: { label: 'planning_session', color: 'warning' },
};

const titleOf = (row, t) =>
  ({
    season: () => row.planName,
    mesocycle: () => row.mesocycleName || t('season_mesocycle'),
    week: () => fDateRangeShortLabel(noon(row.week.startDate), noon(row.week.endDate), true),
    session: () => row.session.title,
  })[row.kind]();

const hrefOf = (row) =>
  ({
    season: () => routes.seasonDetails(row.planId),
    mesocycle: () => routes.mesocycle(row.planId, row.mesocycleId),
    week: () => weekHref(row.week.startDate, row.week.id),
    session: () => routes.details(row.id),
  })[row.kind]();

// One list with everything that waits for my review.
export function PendingReviews() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { to } = useTrail();
  const { workspaces, selectedWorkspace, selectWorkspace } = useWorkspace();
  const { users } = useGetUsers(selectedWorkspace);
  const { pending, pendingLoading, pendingError } = usePendingReviews();

  const open = (row) => {
    // It belongs to another of my categories: change to it first.
    if (row.workspaceId !== selectedWorkspace.id) {
      const target = workspaces.find((item) => item.id === row.workspaceId);
      if (target) selectWorkspace(target);
    }
    const href = hrefOf(row);
    navigate(href, { state: to(href, { name: t('training_inbox_title'), href: routes.inbox }) });
  };

  const detailOf = (row) => [
    row.coachName || users.find((item) => item.id === row.coachId)?.name || t('training_week_unknown_author'),
    row.workspaceName || selectedWorkspace.name,
    row.kind === 'mesocycle' && row.planName,
    row.kind === 'week' && t('training_week_session_count', { count: row.week.sessionIds.length }),
    row.kind === 'session' && row.session.date && fDate(row.session.date),
  ];

  if (pendingLoading) return <LoadingScreen />;

  return (
    <Stack spacing={2}>
      {pendingError && <Alert severity="error">{t('planning_pending_error')}</Alert>}
      {!pendingError && !pending.length && (
        <EmptyContent filled title={t('planning_pending_empty')} sx={{ py: 6 }} />
      )}
      {pending.map((row) => (
        <Card key={`${row.kind}${row.id}`} sx={{ p: 2 }}>
          <Stack direction={{ xs: 'column', sm: 'row' }} alignItems={{ sm: 'center' }} spacing={2}>
            <Box sx={{ width: 100, flexShrink: 0 }}>
              <Label color={KIND[row.kind].color}>{t(KIND[row.kind].label)}</Label>
            </Box>
            <Box sx={{ flexGrow: 1 }}>
              <Typography variant="subtitle2">{titleOf(row, t)}</Typography>
              <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                {detailOf(row).filter(Boolean).join(' · ')}
              </Typography>
              {row.submittedAt && (
                <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                  {t('training_inbox_submitted_at', { date: fDateTime(row.submittedAt) })}
                </Typography>
              )}
            </Box>
            {row.late && <Label color="error">{t('training_week_late')}</Label>}
            <Button size="small" variant="contained" onClick={() => open(row)}>
              {t('training_inbox_review')}
            </Button>
          </Stack>
        </Card>
      ))}
    </Stack>
  );
}
