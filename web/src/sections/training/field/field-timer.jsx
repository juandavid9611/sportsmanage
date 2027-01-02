import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Collapse from '@mui/material/Collapse';
import IconButton from '@mui/material/IconButton';
import Typography from '@mui/material/Typography';
import LinearProgress from '@mui/material/LinearProgress';

import { LIMITS, totalOf, withSets, withTime, clockText } from 'src/utils/training-timer';

import { Iconify } from 'src/components/iconify';

// ----------------------------------------------------------------------

const COLOR = { work: 'primary', rest: 'warning', done: 'success' };

function Stepper({ label, text, value, limits, onStep }) {
  const { t } = useTranslation();
  const button = (direction, icon, name, disabled) => (
    <IconButton
      aria-label={`${t(name)}: ${label}`}
      disabled={disabled}
      onClick={() => onStep(direction)}
      sx={{ width: 44, height: 44, bgcolor: (theme) => theme.palette.background.neutral }}
    >
      <Iconify icon={icon} />
    </IconButton>
  );
  return (
    <Stack spacing={0.5} alignItems="center">
      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
        {label}
      </Typography>
      <Stack direction="row" alignItems="center">
        {button(-1, 'eva:minus-fill', 'training_field_less', value <= limits[0])}
        <Typography variant="subtitle1" sx={{ width: 52, textAlign: 'center', fontVariantNumeric: 'tabular-nums' }}>
          {text}
        </Typography>
        {button(1, 'mingcute:add-line', 'training_field_more', value >= limits[1])}
      </Stack>
    </Stack>
  );
}

// The clock of one exercise, with its series. `row`: see use-field-session.
export function FieldTimer({ row, onStart, onPause, onSkip, onRestart, onPlan }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const { plan, phase, seconds, running, exercise } = row;
  const started = seconds > 0 || running;
  const done = phase.kind === 'done';
  const color = COLOR[phase.kind];
  const planned = Number(exercise.durationMinutes) || 0;

  const title = {
    work: plan.sets > 1 ? t('training_field_set', { count: phase.set, total: plan.sets }) : t('training_field_work'),
    rest: t('training_field_rest_next', { count: phase.set + 1 }),
    done: t('training_field_done'),
  }[phase.kind];

  return (
    <Stack spacing={1}>
      <Stack direction="row" alignItems="center" spacing={1.5}>
        <Box sx={{ flexGrow: 1, minWidth: 0 }}>
          <Typography variant="subtitle1" sx={{ color: `${color}.main` }}>
            {title}
          </Typography>
          <Typography
            role="timer"
            sx={{
              lineHeight: 1,
              fontWeight: 800,
              fontSize: { xs: 56, md: 72 },
              fontVariantNumeric: 'tabular-nums',
              ...(started && !running && !done && { color: 'text.disabled' }),
            }}
          >
            {clockText(done ? 0 : phase.left)}
          </Typography>
        </Box>
        {done ? (
          <Button
            size="large"
            variant="soft"
            color="success"
            disabled={plan.sets >= LIMITS.sets[1]}
            startIcon={<Iconify icon="mingcute:add-line" />}
            onClick={() => {
              onPlan({ ...plan, fixed: true, sets: plan.sets + 1 });
              onStart();
            }}
            sx={{ height: 64 }}
          >
            {t('training_field_another')}
          </Button>
        ) : (
          <Button
            size="large"
            color={running ? 'inherit' : 'primary'}
            variant={running ? 'soft' : 'contained'}
            startIcon={<Iconify icon={running ? 'solar:pause-bold' : 'solar:play-bold'} width={28} />}
            onClick={running ? onPause : onStart}
            sx={{ height: 64, minWidth: 136, fontSize: 18 }}
          >
            {t(running ? 'training_field_pause' : started ? 'training_field_resume' : 'training_field_start')}
          </Button>
        )}
      </Stack>

      <LinearProgress
        color={color}
        variant="determinate"
        aria-label={t('training_field_progress')}
        value={(seconds / totalOf(plan)) * 100}
        sx={{ height: 8, borderRadius: 1 }}
      />

      <Stack direction="row" alignItems="center" justifyContent="space-between" sx={{ minHeight: 36 }}>
        {started ? (
          <>
            <Button color="inherit" startIcon={<Iconify icon="solar:restart-bold" />} onClick={onRestart}>
              {t('training_field_restart')}
            </Button>
            {!done && (
              <Button color="inherit" endIcon={<Iconify icon="solar:skip-next-bold" />} onClick={onSkip}>
                {t(phase.kind === 'rest' ? 'training_field_skip_rest' : 'training_field_skip_set')}
              </Button>
            )}
          </>
        ) : (
          <Button
            color="inherit"
            aria-expanded={open}
            startIcon={<Iconify icon="solar:settings-bold" />}
            endIcon={<Iconify icon={open ? 'eva:arrow-ios-downward-fill' : 'eva:arrow-ios-upward-fill'} />}
            onClick={() => setOpen(!open)}
          >
            {plan.sets > 1
              ? t('training_field_plan', {
                  sets: plan.sets,
                  work: clockText(plan.work),
                  rest: clockText(plan.rest),
                })
              : t('training_field_split')}
          </Button>
        )}
      </Stack>

      <Collapse in={open && !started} unmountOnExit>
        <Stack direction="row" useFlexGap spacing={1} justifyContent="space-around" sx={{ flexWrap: 'wrap' }}>
          <Stepper
            label={t('training_field_sets')}
            text={plan.sets}
            value={plan.sets}
            limits={LIMITS.sets}
            onStep={(direction) => onPlan(withSets(plan, plan.sets + direction))}
          />
          <Stepper
            label={t('training_field_each')}
            text={clockText(plan.work)}
            value={plan.work}
            limits={LIMITS.work}
            onStep={(direction) => onPlan(withTime(plan, 'work', direction))}
          />
          {plan.sets > 1 && (
            <Stepper
              label={t('training_field_rest')}
              text={clockText(plan.rest)}
              value={plan.rest}
              limits={LIMITS.rest}
              onStep={(direction) => onPlan(withTime(plan, 'rest', direction))}
            />
          )}
        </Stack>
        <Typography variant="caption" component="div" sx={{ mt: 1, textAlign: 'center', color: 'text.secondary' }}>
          {t(planned ? 'training_field_total_of' : 'training_field_total', {
            total: clockText(totalOf(plan)),
            planned,
          })}
        </Typography>
      </Collapse>
    </Stack>
  );
}
