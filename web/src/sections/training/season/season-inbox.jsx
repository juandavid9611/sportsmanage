import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';

import { fDateTime } from 'src/utils/format-time';

import { useGetSeasonInbox } from 'src/actions/season-plans';
import { useWorkspace } from 'src/workspace/workspace-provider';

// ----------------------------------------------------------------------

// The seasons and mesocycles that wait for my review, of every category I review.
export function SeasonInbox() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { workspaces, selectedWorkspace, selectWorkspace } = useWorkspace();
  const { seasonInbox } = useGetSeasonInbox(selectedWorkspace?.id);

  if (!seasonInbox.length) return null;

  const open = (row) => {
    if (row.workspaceId !== selectedWorkspace.id) {
      const target = workspaces.find((item) => item.id === row.workspaceId);
      if (target) selectWorkspace(target);
    }
    const routes = paths.dashboard.trainingSessions;
    navigate(
      row.mesocycleId
        ? routes.mesocycle(row.planId, row.mesocycleId)
        : routes.seasonDetails(row.planId)
    );
  };

  return (
    <Stack spacing={2} sx={{ mb: 4 }}>
      <Typography variant="h6">{t('season_inbox_title')}</Typography>
      {seasonInbox.map((row) => (
        <Card key={`${row.planId}${row.mesocycleId || ''}`} sx={{ p: 2 }}>
          <Stack direction={{ xs: 'column', sm: 'row' }} alignItems={{ sm: 'center' }} spacing={2}>
            <Box sx={{ flexGrow: 1 }}>
              <Typography variant="subtitle2">
                {row.mesocycleId ? `${t('season_mesocycle')} · ${row.mesocycleName}` : row.planName}
              </Typography>
              <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                {[
                  row.coachName || t('training_week_unknown_author'),
                  row.workspaceName,
                  row.mesocycleId && row.planName,
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </Typography>
              <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                {t('training_inbox_submitted_at', { date: fDateTime(row.submittedAt) })}
              </Typography>
            </Box>
            <Button size="small" variant="contained" onClick={() => open(row)}>
              {t('training_inbox_review')}
            </Button>
          </Stack>
        </Card>
      ))}
      <Typography variant="h6" sx={{ pt: 2 }}>
        {t('season_weeks')}
      </Typography>
    </Stack>
  );
}
