import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Typography from '@mui/material/Typography';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { fDate } from 'src/utils/format-time';
import { nextStep } from 'src/utils/training-season';
import { mondayOf, localDay } from 'src/utils/training-week';

import { Iconify } from 'src/components/iconify';

import { noon, mesocycleName } from './season-options';

// ----------------------------------------------------------------------

const routes = paths.dashboard.trainingSessions;

// "Your next step", for the author of the plan. `weeks`: the ones they planned.
export function NextStepCard({ plan, weeks, stateFor }) {
  const { t } = useTranslation();
  const step = nextStep({ plan, weeks, today: localDay(Date.now()) });

  const href = {
    create: () => routes.newSeason,
    divide: () => `${routes.editSeason(plan.id)}?step=3`,
    fix_season: () => routes.editSeason(plan.id),
    submit_season: () => `${routes.editSeason(plan.id)}?step=4`,
    fix_mesocycle: () => routes.mesocycle(plan.id, step.mesocycle.id),
    plan_mesocycle: () => routes.mesocycle(plan.id, step.mesocycle.id),
    plan_week: () => `${routes.week}?date=${step.monday}`,
    submit_week: () => `${routes.week}?date=${mondayOf(step.week.startDate)}&id=${step.week.id}`,
    ready: () => routes.library,
  }[step.key]();

  return (
    <Card sx={{ p: 2.5, bgcolor: 'primary.lighter', color: 'primary.darker' }}>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2} alignItems={{ sm: 'center' }}>
        <Iconify icon="solar:round-arrow-right-bold" width={36} sx={{ flexShrink: 0 }} />
        <Box sx={{ flexGrow: 1 }}>
          <Typography variant="overline">{t('season_next_step')}</Typography>
          <Typography variant="subtitle1">
            {t(`season_step_${step.key}`, {
              name: step.mesocycle && mesocycleName(step.mesocycle, t),
              date: step.monday && fDate(noon(step.monday), 'D MMM'),
            })}
          </Typography>
        </Box>
        <Button
          component={RouterLink}
          href={href}
          state={stateFor(href)}
          variant="contained"
          color="primary"
          sx={{ flexShrink: 0 }}
        >
          {t(`season_step_${step.key}_action`)}
        </Button>
      </Stack>
    </Card>
  );
}
