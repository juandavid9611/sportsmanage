import dayjs from 'dayjs';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import { MobileTimePicker } from '@mui/x-date-pickers/MobileTimePicker';

import { fDate } from 'src/utils/format-time';
import { addDays, DEFAULT_HOUR } from 'src/utils/training-week';
import { isLocked, fitBlocks, PERIOD_DAYS } from 'src/utils/training-season';

import { Iconify } from 'src/components/iconify';

import { DayField } from './day-field';
import { STAGES } from './season-options';

// ----------------------------------------------------------------------

const MONDAY = '2024-01-01';
const weekdayName = (weekday) => fDate(`${addDays(MONDAY, weekday)}T12:00:00`, 'dddd');

// Step 1: name, dates and usual training days.
export function SeasonBasics({ form, onChange }) {
  const { t } = useTranslation();

  // The dates cannot leave out a mesocycle that was already submitted.
  const locked = form.mesocycles.filter(isLocked);

  const changeDates = (dates) => {
    const next = { startDate: form.startDate, endDate: form.endDate, ...dates };
    onChange({
      ...dates,
      periods: fitBlocks(form.periods, form, next, PERIOD_DAYS),
      mesocycles: fitBlocks(form.mesocycles, form, next),
    });
  };

  const setDay = (index, changes) =>
    onChange({
      trainingDays: form.trainingDays.map((day, i) => (i === index ? { ...day, ...changes } : day)),
    });

  const addDay = () => {
    const last = form.trainingDays.at(-1);
    onChange({
      trainingDays: [
        ...form.trainingDays,
        {
          weekday: last ? (last.weekday + 2) % 7 : 1,
          time: last?.time || DEFAULT_HOUR,
          location: last?.location || '',
        },
      ],
    });
  };

  return (
    <Stack spacing={3}>
      <TextField
        label={t('season_name')}
        placeholder={t('season_name_example')}
        value={form.name}
        onChange={(event) => onChange({ name: event.target.value })}
        inputProps={{ maxLength: 120 }}
      />
      <Box
        sx={{ gap: 2, display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(3, 1fr)' } }}
      >
        <DayField
          label={t('training_week_from')}
          value={form.startDate}
          min={addDays(form.endDate, -549)}
          max={[addDays(form.endDate, -13), ...locked.map((block) => block.startDate)].sort()[0]}
          onChange={(startDate) => changeDates({ startDate })}
        />
        <DayField
          label={t('training_week_to')}
          value={form.endDate}
          min={[addDays(form.startDate, 13), ...locked.map((block) => block.endDate)].sort().at(-1)}
          max={addDays(form.startDate, 549)}
          onChange={(endDate) => changeDates({ endDate })}
        />
        <TextField
          select
          size="small"
          label={t('season_stage')}
          value={form.stage || ''}
          onChange={(event) => onChange({ stage: event.target.value || null })}
          InputLabelProps={{ shrink: true }}
          SelectProps={{ displayEmpty: true }}
        >
          <MenuItem value="">{t('training_week_none')}</MenuItem>
          {STAGES.map((stage) => (
            <MenuItem key={stage} value={stage}>
              {t(`season_stage_${stage}`)}
            </MenuItem>
          ))}
        </TextField>
      </Box>
      {form.stage === 'initiation' && <Alert severity="info">{t('season_initiation_hint')}</Alert>}

      <Stack spacing={2} alignItems="flex-start">
        <Typography variant="subtitle1">{t('season_training_days')}</Typography>
        {form.trainingDays.map((day, index) => (
          <Box
            // eslint-disable-next-line react/no-array-index-key
            key={index}
            sx={{
              gap: 1.5,
              width: 1,
              display: 'grid',
              alignItems: 'center',
              gridTemplateColumns: { xs: '1fr 1fr auto', sm: '180px 140px 1fr auto' },
            }}
          >
            <TextField
              select
              size="small"
              label={t('season_day')}
              value={day.weekday}
              onChange={(event) => setDay(index, { weekday: event.target.value })}
              sx={{ textTransform: 'capitalize' }}
            >
              {[0, 1, 2, 3, 4, 5, 6].map((weekday) => (
                <MenuItem key={weekday} value={weekday} sx={{ textTransform: 'capitalize' }}>
                  {weekdayName(weekday)}
                </MenuItem>
              ))}
            </TextField>
            <MobileTimePicker
              label={t('season_time')}
              value={dayjs(`${MONDAY}T${day.time}:00`)}
              onChange={(value) =>
                value?.isValid() && setDay(index, { time: value.format('HH:mm') })
              }
              slotProps={{ textField: { size: 'small' } }}
            />
            <TextField
              size="small"
              label={t('season_place')}
              value={day.location}
              onChange={(event) => setDay(index, { location: event.target.value })}
              inputProps={{ maxLength: 200 }}
              sx={{ order: { xs: 1, sm: 0 }, gridColumn: { xs: '1 / -1', sm: 'auto' } }}
            />
            <IconButton
              color="error"
              aria-label={t('season_remove_day')}
              onClick={() =>
                onChange({ trainingDays: form.trainingDays.filter((_, i) => i !== index) })
              }
            >
              <Iconify icon="solar:trash-bin-trash-bold" />
            </IconButton>
          </Box>
        ))}
        <Button
          size="small"
          variant="soft"
          disabled={form.trainingDays.length >= 14}
          startIcon={<Iconify icon="mingcute:add-line" />}
          onClick={addDay}
        >
          {t('season_add_day')}
        </Button>
      </Stack>
    </Stack>
  );
}
