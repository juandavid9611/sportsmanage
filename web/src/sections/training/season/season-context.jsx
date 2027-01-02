import { useTranslation } from 'react-i18next';

import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';

import { paths } from 'src/routes/paths';
import { RouterLink } from 'src/routes/components';

import { weeksOf, blockAt } from 'src/utils/training-season';

import { mesocycleName } from './season-options';

// ----------------------------------------------------------------------

// Where a week is in the season of its coach: mesocycle, number of week and planned load.
export function SeasonContext({ plan, monday, stateFor, sx }) {
  const { t } = useTranslation();
  const weekOf = (block) =>
    weeksOf(block.startDate, block.endDate).findIndex((week) => week.monday === monday);
  const block =
    plan.mesocycles.find((item) => weekOf(item) >= 0) || blockAt(plan.mesocycles, monday);
  if (!block) return null;
  const index = weekOf(block);
  const href = paths.dashboard.trainingSessions.mesocycle(plan.id, block.id);
  const load = plan.stage !== 'initiation' && block.loads[index];
  return (
    <Alert
      severity="info"
      icon={false}
      action={
        <Button
          size="small"
          color="inherit"
          component={RouterLink}
          href={href}
          state={stateFor(href)}
        >
          {t('season_open_mesocycle')}
        </Button>
      }
      sx={sx}
    >
      {[
        mesocycleName(block, t),
        t('season_week_of', {
          count: index + 1,
          total: weeksOf(block.startDate, block.endDate).length,
        }),
        load && `${t('training_week_load')}: ${t(`training_load_${load}`)}`,
        block.objective,
      ]
        .filter(Boolean)
        .join(' · ')}
    </Alert>
  );
}

export const mesocycleObjective = (plan, monday) =>
  plan?.mesocycles.find((block) =>
    weeksOf(block.startDate, block.endDate).some((week) => week.monday === monday)
  )?.objective || '';
