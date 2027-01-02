import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Typography from '@mui/material/Typography';

import { fDate } from 'src/utils/format-time';
import { weekLoad } from 'src/utils/training-load';

import { Iconify } from 'src/components/iconify';

import { LoadBars, LoadLegend } from './load-bars';

// ----------------------------------------------------------------------

// Planned against real load, day by day. Numbers for the staff to decide with, never a diagnosis.
export function WeekLoadCard({ week }) {
  const { t, i18n } = useTranslation();
  const [details, setDetails] = useState(false);
  const load = weekLoad(week);
  const { planned, real } = load;

  const shown = (value, digits = 0) =>
    value === null ? '—' : value.toLocaleString(i18n.language, { minimumFractionDigits: digits, maximumFractionDigits: digits });
  const empty = planned.total === null && real.total === null;

  const figure = (label, value, detail) => (
    <Box>
      <Typography variant="body2" sx={{ color: 'text.secondary' }}>
        {t(label)}
      </Typography>
      <Typography variant="h4">{value}</Typography>
      <Typography variant="caption" component="div" sx={{ color: 'text.secondary' }}>
        {detail}
      </Typography>
    </Box>
  );

  // The real ones only once every session says how it went: half a week would look like an easy one.
  const source = real.complete ? 'real' : 'planned';
  const ratio = load[source];
  const ratioOf = ratio.complete ? t(`training_load_of_${source}`) : t('training_load_incomplete');
  const notComputable = ratio.complete && ratio.monotony === null;

  return (
    <Card sx={{ p: { xs: 2, md: 3 } }}>
      <Stack direction="row" alignItems="center" useFlexGap spacing={2} sx={{ mb: 2, flexWrap: 'wrap' }}>
        <Typography variant="h6" sx={{ flexGrow: 1 }}>
          {t('training_load_title')}
        </Typography>
        {!empty && <LoadLegend />}
      </Stack>

      {empty ? (
        <Typography variant="body2" sx={{ color: 'text.secondary' }}>
          {t('training_load_empty')}
        </Typography>
      ) : (
        <Box sx={{ gap: 3, display: 'grid', alignItems: 'start', gridTemplateColumns: { xs: 'minmax(0, 1fr)', md: 'minmax(0, 3fr) minmax(0, 2fr)' } }}>
          <LoadBars
            items={load.days.map((day) => ({
              key: day.date,
              planned: day.planned,
              real: day.real,
              label: (
                <Box component="span" sx={{ textTransform: 'capitalize' }}>
                  {fDate(`${day.date}T12:00:00`, 'ddd')}
                </Box>
              ),
              icon: day.isMatch && (
                <Iconify
                  width={14}
                  icon="solar:football-bold-duotone"
                  aria-label={t('training_load_match')}
                  sx={{ color: 'primary.main' }}
                />
              ),
            }))}
          />

          <Box sx={{ gap: 2, display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
            {figure(
              'training_load_total_planned',
              shown(planned.total),
              t('training_load_with_effort', { count: planned.count, total: load.sessions })
            )}
            {figure(
              'training_load_total_real',
              shown(real.total),
              t('training_load_recorded', { count: real.count, total: load.sessions })
            )}
            {details && figure(
              'training_load_monotony',
              shown(ratio.monotony, 2),
              <>
                {notComputable ? t('training_load_not_computable') : ratioOf}
                <br />
                {t('training_load_monotony_hint')}
              </>
            )}
            {details && figure(
              'training_load_strain',
              shown(ratio.strain),
              <>
                {notComputable ? t('training_load_not_computable') : ratioOf}
                <br />
                {t('training_load_strain_hint')}
              </>
            )}
            <Box sx={{ gridColumn: '1 / -1' }}>
              <Button size="small" variant="soft" color="inherit" aria-expanded={details} onClick={() => setDetails(!details)}>
                {t(details ? 'training_load_less' : 'training_load_more')}
              </Button>
            </Box>
          </Box>
        </Box>
      )}
      <Typography variant="caption" component="p" sx={{ mt: 2, mb: 0, color: 'text.secondary' }}>
        {t('training_load_note')}
      </Typography>
    </Card>
  );
}
