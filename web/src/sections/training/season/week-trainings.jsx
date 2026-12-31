import { useTranslation } from 'react-i18next';

import Typography from '@mui/material/Typography';

import { addDays } from 'src/utils/training-week';
import { fDate, fTime } from 'src/utils/format-time';

import { useGetWeekCalendar } from 'src/actions/microcycles';

import { noon } from './season-options';

// ----------------------------------------------------------------------

// The trainings the calendar already has in a week of a mesocycle. The whole week is asked for, as its own page does.
export function WeekTrainings({ week, workspaceId, sx }) {
  const { t } = useTranslation();
  const { calendar, calendarLoading, calendarError } = useGetWeekCalendar(
    workspaceId,
    week.monday,
    addDays(week.monday, 6)
  );

  const trainings = calendar
    .filter((day) => day.date >= week.startDate && day.date <= week.endDate)
    .flatMap((day) =>
      day.trainings.map((training) =>
        [fDate(noon(day.date), 'ddd D'), !training.allDay && fTime(training.start)].filter(Boolean).join(' ')
      )
    );

  let text = t('season_no_trainings');
  if (trainings.length) text = `${t('season_training_count', { count: trainings.length })}: ${trainings.join(' · ')}`;
  if (calendarLoading) text = '…';
  if (calendarError) text = t('season_trainings_error');

  return (
    <Typography variant="caption" sx={{ color: calendarError ? 'error.main' : 'text.secondary', ...sx }}>
      {text}
    </Typography>
  );
}
