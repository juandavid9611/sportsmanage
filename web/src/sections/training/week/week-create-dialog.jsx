import dayjs from 'dayjs';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import Checkbox from '@mui/material/Checkbox';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import { DatePicker } from '@mui/x-date-pickers/DatePicker';
import FormControlLabel from '@mui/material/FormControlLabel';
import CircularProgress from '@mui/material/CircularProgress';

import { fDate } from 'src/utils/format-time';
import { atHour, addDays, mondayOf, countDays, suggestDays, TEMPLATE_SIZES } from 'src/utils/training-week';

import { createWeek, useGetWeeks, useGetWeekCalendar } from 'src/actions/microcycles';

import { Label } from 'src/components/label';
import { toast } from 'src/components/snackbar';

import { LABEL_COLOR } from './week-options';
import { mesocycleObjective } from '../season/season-context';

// ----------------------------------------------------------------------

// `season`: the one of the coach, if any. It gives the first objective and the usual days.
export function WeekCreateDialog({ onClose, onCreated, workspaceId, userId, startDate, season }) {
  const { t } = useTranslation();

  const [start, setStart] = useState(startDate);
  const [end, setEnd] = useState(addDays(startDate, 6));
  const [objective, setObjective] = useState(() => mesocycleObjective(season, startDate));
  const [picked, setPicked] = useState(null); // null: still the suggestion
  const [copyId, setCopyId] = useState(null);
  const [saving, setSaving] = useState(false);

  const length = countDays(start, end);
  const validDates = length >= 3 && length <= 14;

  const { calendar, calendarLoading, calendarError } = useGetWeekCalendar(
    workspaceId,
    validDates ? start : null,
    end
  );
  // The last week I planned in the four weeks before.
  const { weeks } = useGetWeeks(workspaceId, addDays(start, -28), addDays(start, -1));
  const previous = weeks.filter((item) => item.createdBy === userId && item.startDate < start).pop();

  // The trainings already on the calendar are the best first suggestion.
  const fromCalendar = calendar.filter((day) => day.trainings.length).map((day) => day.date);
  // Then the usual days of the season.
  const simple = season?.stage === 'initiation';
  const usual = (date) => season?.trainingDays.find((day) => addDays(mondayOf(date), day.weekday) === date);
  const fromSeason = calendar.filter((day) => day.matchOffset !== 0 && usual(day.date)).map((day) => day.date);
  const suggested =
    [fromCalendar, fromSeason].find((days) => days.length) || (calendar.length && suggestDays(calendar, 3)) || [];
  const selected = (picked || suggested).filter((day) => day >= start && day <= end);

  const sameDays = (days) => days.length === selected.length && days.every((day) => selected.includes(day));
  const choose = (days) => {
    setCopyId(null);
    setPicked(days);
  };
  const toggle = (day) =>
    choose(selected.includes(day) ? selected.filter((item) => item !== day) : [...selected, day].sort());

  const handleCreate = async () => {
    setSaving(true);
    try {
      const body = { startDate: start, endDate: end, objective };
      if (copyId) body.copyFrom = copyId;
      else {
        const days = calendar.filter((day) => selected.includes(day.date));
        body.days = days.map((day) => ({
          date: day.date,
          orientation: simple ? null : day.suggestedOrientation,
          load: simple ? null : day.suggestedLoad,
        }));
        body.sessions = days.flatMap((day) => {
          const title = day.suggestedOrientation && !simple
            ? t(`training_orientation_${day.suggestedOrientation}`)
            : t('training_week_default_session');
          if (!day.trainings.length) {
            const { time, location } = usual(day.date) || {};
            return [{ title, date: atHour(day.date, time), location: location || '' }];
          }
          return day.trainings.map((training) => ({
            title,
            date: training.allDay ? atHour(day.date, usual(day.date)?.time) : training.start,
            location: training.location,
            eventId: training.id,
          }));
        });
      }
      const week = await createWeek(body, workspaceId);
      toast.success(t('training_week_created'));
      onCreated(week);
      onClose();
    } catch (error) {
      console.error(error);
      toast.error(t(error?.status === 409 ? 'training_week_already_exists' : 'training_week_save_error'));
    } finally {
      setSaving(false);
    }
  };

  const renderDays = calendar.map((day) => (
    <Stack
      key={day.date}
      direction="row"
      alignItems="center"
      spacing={1}
      sx={{ py: 0.25, borderBottom: (theme) => `dashed 1px ${theme.palette.divider}` }}
    >
      <FormControlLabel
        control={<Checkbox checked={selected.includes(day.date)} onChange={() => toggle(day.date)} />}
        label={fDate(`${day.date}T12:00:00`, 'ddd D MMM')}
        sx={{ flexGrow: 1, textTransform: 'capitalize' }}
      />
      {day.trainings.length > 0 && (
        <Typography variant="caption" sx={{ color: 'text.secondary' }}>
          {t('training_week_on_calendar')}
        </Typography>
      )}
      {day.suggestedOrientation && !simple && (
        <Typography variant="caption" sx={{ color: 'text.secondary' }}>
          {t(`training_orientation_${day.suggestedOrientation}`)}
        </Typography>
      )}
      {day.matchLabel && !simple && <Label color={LABEL_COLOR(day.matchOffset)}>{day.matchLabel}</Label>}
    </Stack>
  ));

  return (
    <Dialog open fullWidth maxWidth="sm" onClose={saving ? undefined : onClose}>
      <DialogTitle>{t('training_week_plan')}</DialogTitle>

      <DialogContent>
        <Stack spacing={3} sx={{ pt: 1 }}>
          <Box sx={{ gap: 2, display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' } }}>
            <DatePicker
              label={t('training_week_from')}
              value={dayjs(start)}
              onChange={(value) => {
                if (!value?.isValid()) return;
                const day = value.format('YYYY-MM-DD');
                setStart(day);
                setEnd(addDays(day, validDates ? length - 1 : 6));
                setPicked(null);
              }}
              slotProps={{ textField: { size: 'small' } }}
            />
            <DatePicker
              label={t('training_week_to')}
              value={dayjs(end)}
              onChange={(value) => value?.isValid() && setEnd(value.format('YYYY-MM-DD'))}
              slotProps={{
                textField: {
                  size: 'small',
                  error: !validDates,
                  helperText: !validDates && t('training_week_length_error'),
                },
              }}
            />
          </Box>

          <TextField
            size="small"
            label={t('training_week_objective')}
            placeholder={t('training_week_objective_hint')}
            value={objective}
            onChange={(event) => setObjective(event.target.value)}
            inputProps={{ maxLength: 2000 }}
          />

          <Stack spacing={1}>
            <Typography variant="subtitle2">{t('training_week_start_from')}</Typography>
            <Stack direction="row" useFlexGap spacing={1} sx={{ flexWrap: 'wrap' }}>
              {fromCalendar.length > 0 && (
                <Chip
                  label={t('training_week_from_calendar')}
                  variant={!copyId && sameDays(fromCalendar) ? 'filled' : 'outlined'}
                  onClick={() => choose(fromCalendar)}
                />
              )}
              {fromSeason.length > 0 && (
                <Chip
                  label={t('season_training_days')}
                  variant={!copyId && sameDays(fromSeason) ? 'filled' : 'outlined'}
                  onClick={() => choose(fromSeason)}
                />
              )}
              {calendar.length > 0 &&
                TEMPLATE_SIZES.map((size) => {
                  const days = suggestDays(calendar, size);
                  return (
                    days.length === size && (
                      <Chip
                        key={size}
                        label={t('training_week_template', { count: size })}
                        variant={!copyId && sameDays(days) ? 'filled' : 'outlined'}
                        onClick={() => choose(days)}
                      />
                    )
                  );
                })}
              {previous && (
                <Chip
                  color="primary"
                  label={t('training_week_copy_previous')}
                  variant={copyId ? 'filled' : 'outlined'}
                  onClick={() => setCopyId(copyId ? null : previous.id)}
                />
              )}
            </Stack>
          </Stack>

          {copyId && (
            <Alert severity="info">
              {t('training_week_copy_hint', {
                from: fDate(`${previous?.startDate}T12:00:00`),
                count: previous?.sessionIds.length || 0,
              })}
            </Alert>
          )}
          {calendarError && <Alert severity="error">{t('training_week_load_error')}</Alert>}
          {calendarLoading && <CircularProgress size={24} sx={{ alignSelf: 'center' }} />}
          {!copyId && validDates && <div>{renderDays}</div>}
        </Stack>
      </DialogContent>

      <DialogActions>
        <Button variant="soft" color="inherit" onClick={onClose} disabled={saving}>
          {t('cancel')}
        </Button>
        <LoadingButton
          variant="contained"
          loading={saving}
          disabled={!validDates || calendarLoading || !!calendarError}
          onClick={handleCreate}
        >
          {copyId ? t('training_week_copy') : t('training_week_create', { count: selected.length })}
        </LoadingButton>
      </DialogActions>
    </Dialog>
  );
}
