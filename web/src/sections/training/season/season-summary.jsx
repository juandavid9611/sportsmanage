import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';

import { fDate } from 'src/utils/format-time';
import { addDays } from 'src/utils/training-week';

import { Label } from 'src/components/label';

import { noon, MOMENTS } from './season-options';

// ----------------------------------------------------------------------

export const trainingDayText = (day) =>
  [`${fDate(noon(addDays('2024-01-01', day.weekday)), 'ddd')} ${day.time}`, day.location]
    .filter(Boolean)
    .join(' · ');

export const hasSummary = (plan) =>
  [plan.system, plan.alternateSystem, plan.diagnosis, ...Object.values(plan.principles)].some((text) => text?.trim()) ||
  plan.trainingDays.length > 0 ||
  plan.objectives.some((item) => item.text.trim());

// What was written of the season, to read it.
export function SeasonSummary({ plan }) {
  const { t } = useTranslation();
  const principles = MOMENTS.filter((moment) => plan.principles[moment]?.trim());
  const objectives = plan.objectives.filter((item) => item.text.trim());

  const field = (label, text) => (
    <div key={label}>
      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
        {label}
      </Typography>
      <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>
        {text}
      </Typography>
    </div>
  );

  const systems = [plan.system, plan.alternateSystem].filter(Boolean).join(' / ');
  if (!hasSummary(plan)) return null;

  return (
    <Box
      sx={{
        gap: 3,
        display: 'grid',
        alignItems: 'start',
        gridTemplateColumns: { xs: '1fr', md: 'repeat(2, 1fr)' },
      }}
    >
      <Card sx={{ p: 3 }}>
        <Stack spacing={2}>
          <Typography variant="h6">{t('season_model')}</Typography>
          {systems && field(t('season_system'), systems)}
          {principles.map((moment) => field(t(`season_moment_${moment}`), plan.principles[moment]))}
          {plan.trainingDays.length > 0 &&
            field(t('season_training_days'), plan.trainingDays.map(trainingDayText).join('\n'))}
        </Stack>
      </Card>
      <Card sx={{ p: 3 }}>
        <Stack spacing={2}>
          <Typography variant="h6">{t('season_objectives')}</Typography>
          {objectives.map((item) => (
            <Stack key={item.id} spacing={0.5} alignItems="flex-start">
              <Label>{t(`season_dimension_${item.dimension}`)}</Label>
              <Typography variant="body2">{item.text}</Typography>
              {(item.indicator || item.target) && (
                <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                  {[item.indicator, item.target].filter(Boolean).join(': ')}
                </Typography>
              )}
            </Stack>
          ))}
          {plan.diagnosis && field(t('season_diagnosis'), plan.diagnosis)}
        </Stack>
      </Card>
    </Box>
  );
}
