import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Card from '@mui/material/Card';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Tooltip from '@mui/material/Tooltip';
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import CardActionArea from '@mui/material/CardActionArea';

import { fDate, fTime } from 'src/utils/format-time';
import { localDay, sessionMinutes } from 'src/utils/training-week';
import { isDue, realLoad, plannedLoad } from 'src/utils/training-load';

import { Label } from 'src/components/label';
import { Iconify } from 'src/components/iconify';

import { LOADS, LOAD_COLOR, LABEL_COLOR, ORIENTATIONS, STATUS_COLOR, OUTCOME_COLOR } from './week-options';

// ----------------------------------------------------------------------

const labelHint = (offset) => {
  if (offset === 0) return 'training_md_today';
  return offset > 0 ? 'training_md_after' : 'training_md_before';
};

// `simple`: the youngest categories, without match-day labels or loads.
export function WeekDayCard({ day, plan, sessions, canEdit, simple, busy, canRecord, onRecord, onField, onChange, onNewSession, onOpen, onRemove }) {
  const { t } = useTranslation();
  const isMatch = day.matchOffset === 0;
  const pending = day.trainings.filter((training) => !sessions.some((session) => session.eventId === training.id));

  // Nobody has to fill in the days without training.
  const editPlan = canEdit && !isMatch && (sessions.length > 0 || !!plan.orientation || !!plan.load);

  const select = (name, label, options, prefix, suggestion) => (
    <TextField
      select
      size="small"
      label={t(label)}
      value={plan[name] || ''}
      onChange={(event) => onChange({ [name]: event.target.value || null })}
      helperText={!plan[name] && suggestion ? t('training_week_suggested', { value: t(`${prefix}_${suggestion}`) }) : ''}
      InputLabelProps={{ shrink: true }}
      SelectProps={{ displayEmpty: true }}
    >
      <MenuItem value="">{t('training_week_none')}</MenuItem>
      {options.map((option) => (
        <MenuItem key={option} value={option}>
          {t(`${prefix}_${option}`)}
        </MenuItem>
      ))}
    </TextField>
  );

  const loadText = (session) =>
    [
      [plannedLoad(session), 'training_load_planned_short'],
      [realLoad(session), 'training_load_real_short'],
    ]
      .filter(([load]) => load !== null)
      .map(([load, key]) => t(key, { load }))
      .join(' · ');

  return (
    <Card
      sx={{ p: 2, ...(isMatch && { border: (theme) => `solid 1px ${theme.palette.primary.main}` }) }}
    >
      <Stack spacing={1.5}>
        <Stack direction="row" alignItems="center" justifyContent="space-between">
          <Typography variant="subtitle1" sx={{ textTransform: 'capitalize' }}>
            {fDate(`${day.date}T12:00:00`, 'ddd D MMM')}
          </Typography>
          {day.matchLabel && !simple && (
            <Tooltip title={t(labelHint(day.matchOffset), { count: Math.abs(day.matchOffset) })}>
              <Label color={LABEL_COLOR(day.matchOffset)}>{day.matchLabel}</Label>
            </Tooltip>
          )}
        </Stack>

        {day.matches.map((match) => (
          <Stack key={match.id} direction="row" spacing={1} sx={{ color: 'primary.main' }}>
            <Iconify icon="solar:football-bold-duotone" sx={{ flexShrink: 0 }} />
            <Typography variant="body2">
              {match.allDay ? match.title : `${match.title} · ${fTime(match.start)}`}
            </Typography>
          </Stack>
        ))}

        {editPlan && (
          <Stack spacing={1.5}>
            {select('orientation', 'training_week_orientation', ORIENTATIONS, 'training_orientation', simple ? null : day.suggestedOrientation)}
            {!simple && select('load', 'training_week_load', LOADS, 'training_load', day.suggestedLoad)}
          </Stack>
        )}
        {canEdit && !simple && !isMatch && !editPlan && day.suggestedOrientation && (
          <Typography variant="caption" sx={{ color: 'text.secondary' }}>
            {t('training_week_day_hint', {
              orientation: t(`training_orientation_${day.suggestedOrientation}`),
              load: t(`training_load_${day.suggestedLoad}`).toLowerCase(),
            })}
          </Typography>
        )}
        {!canEdit && (plan.orientation || plan.load) && (
          <Stack direction="row" spacing={1}>
            {plan.orientation && <Label>{t(`training_orientation_${plan.orientation}`)}</Label>}
            {plan.load && !simple && <Label color={LOAD_COLOR[plan.load]}>{`${t('training_week_load')}: ${t(`training_load_${plan.load}`)}`}</Label>}
          </Stack>
        )}

        {sessions.map((session) => (
          <Box key={session.id} sx={{ borderRadius: 1, bgcolor: (theme) => theme.palette.background.neutral }}>
            <Stack direction="row" alignItems="center">
              <CardActionArea onClick={() => onOpen(session)} sx={{ p: 1.5, borderRadius: 1 }}>
                <Typography variant="subtitle2">{session.title}</Typography>
                <Typography variant="caption" component="div" sx={{ color: 'text.secondary' }}>
                  {[
                    fTime(session.date),
                    t('training_week_minutes', { count: sessionMinutes(session) }),
                    `${session.exercises.length} ${t('label_exercises')}`,
                  ].join(' · ')}
                </Typography>
                {!simple && loadText(session) && (
                  <Typography variant="caption" component="div" sx={{ color: 'text.secondary' }}>
                    {loadText(session)}
                  </Typography>
                )}
                <Stack direction="row" useFlexGap spacing={0.5} sx={{ mt: 0.5, flexWrap: 'wrap' }}>
                  <Label color={STATUS_COLOR[session.status]}>{t(`training_week_status_${session.status}`)}</Label>
                  {session.result && (
                    <Label color={OUTCOME_COLOR[session.result.outcome]} startIcon={<Iconify icon="solar:running-round-bold" />}>
                      {t(`training_result_${session.result.outcome}`)}
                    </Label>
                  )}
                </Stack>
              </CardActionArea>
              {canEdit && ['draft', 'rejected'].includes(session.status) && (
                <Tooltip title={t('training_week_remove_session')}>
                  <span>
                    <IconButton
                      size="small"
                      disabled={busy}
                      aria-label={t('training_week_remove_session')}
                      onClick={() => onRemove(session)}
                    >
                      <Iconify icon="mingcute:close-line" width={16} />
                    </IconButton>
                  </span>
                </Tooltip>
              )}
            </Stack>
            {canRecord && day.date === localDay(Date.now()) && session.exercises.length > 0 && (
              <Button
                fullWidth
                size="small"
                startIcon={<Iconify icon="solar:stopwatch-bold" />}
                onClick={() => onField(session)}
              >
                {t('training_field')}
              </Button>
            )}
            {canRecord && isDue(session) && (
              <Button
                fullWidth
                size="small"
                color={session.result ? 'inherit' : 'primary'}
                startIcon={<Iconify icon={session.result ? 'solar:pen-bold' : 'solar:clipboard-check-bold'} />}
                onClick={() => onRecord(session)}
              >
                {t(session.result ? 'training_result_edit' : 'training_result_record')}
              </Button>
            )}
          </Box>
        ))}

        {canEdit &&
          pending.map((training) => (
            <Button
              key={training.id}
              size="small"
              variant="soft"
              startIcon={<Iconify icon="solar:running-round-bold" />}
              onClick={() => onNewSession(training)}
            >
              {t('training_week_plan_training', { time: training.allDay ? '' : fTime(training.start) })}
            </Button>
          ))}

        {canEdit && !isMatch && !pending.length && (
          <Button
            size="small"
            color="inherit"
            startIcon={<Iconify icon="mingcute:add-line" />}
            onClick={() => onNewSession()}
          >
            {t('training_week_add_session')}
          </Button>
        )}
      </Stack>
    </Card>
  );
}
