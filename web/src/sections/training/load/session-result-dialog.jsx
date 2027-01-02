import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';

import { fDate } from 'src/utils/format-time';
import { sessionMinutes } from 'src/utils/training-week';
import { realLoad, plannedLoad } from 'src/utils/training-load';

import { clearSessionResult, recordSessionResult } from 'src/actions/training-sessions';

import { toast } from 'src/components/snackbar';
import { Iconify } from 'src/components/iconify';

import { EffortField } from './effort-field';

// ----------------------------------------------------------------------

const OUTCOMES = [
  { value: 'done', icon: 'solar:check-circle-bold' },
  { value: 'partial', icon: 'solar:pen-bold' },
  { value: 'not_done', icon: 'solar:close-circle-bold' },
];

// `simple`: the youngest categories, without effort.
export function SessionResultDialog({ session, simple, workspaceId, onClose }) {
  const { t } = useTranslation();
  const { result } = session;
  const [outcome, setOutcome] = useState(result?.outcome || 'done');
  const [minutes, setMinutes] = useState(String(result?.minutes || sessionMinutes(session) || ''));
  const [rpe, setRpe] = useState(result?.rpe ?? null);
  const [notes, setNotes] = useState(result?.notes || '');
  const [busy, setBusy] = useState(false);
  const [checked, setChecked] = useState(false);

  const trained = outcome !== 'not_done';
  const wrongMinutes = trained && !(Number(minutes) >= 1 && Number(minutes) <= 600);
  const missingEffort = trained && !simple && rpe === null;
  const load = realLoad({ result: { outcome, minutes: Number(minutes) || 0, rpe } });
  const planned = plannedLoad(session);

  const run = async (action, message) => {
    setBusy(true);
    try {
      await action();
      toast.success(t(message));
      onClose();
    } catch (error) {
      console.error(error);
      toast.error(t('training_result_error'));
      setBusy(false);
    }
  };

  const handleSave = () => {
    setChecked(true);
    if (wrongMinutes || missingEffort) return;
    run(
      () => recordSessionResult(session.id, { outcome, minutes: trained ? Number(minutes) : 0, rpe, notes }, workspaceId),
      'training_result_saved'
    );
  };

  return (
    <Dialog open fullWidth maxWidth="sm" onClose={busy ? undefined : onClose}>
      <DialogTitle sx={{ pb: 2 }}>
        {t('training_result_title')}
        <Typography variant="body2" sx={{ color: 'text.secondary' }}>
          {`${session.title} · ${fDate(session.date, 'ddd D MMM')}`}
        </Typography>
      </DialogTitle>
      <DialogContent>
        <Stack spacing={3}>
          <Box sx={{ gap: 1, display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(3, 1fr)' } }}>
            {OUTCOMES.map(({ value, icon }) => (
              <Button
                key={value}
                size="large"
                color={value === outcome ? 'primary' : 'inherit'}
                variant={value === outcome ? 'contained' : 'soft'}
                aria-pressed={value === outcome}
                startIcon={<Iconify icon={icon} />}
                onClick={() => setOutcome(value)}
              >
                {t(`training_result_${value}`)}
              </Button>
            ))}
          </Box>

          {trained && (
            <TextField
              size="small"
              type="number"
              label={t('training_result_minutes')}
              value={minutes}
              onChange={(event) => setMinutes(event.target.value.replace(/\D/g, ''))}
              error={checked && wrongMinutes}
              helperText={
                checked && wrongMinutes
                  ? t('training_result_minutes_needed')
                  : t('training_result_minutes_planned', { count: sessionMinutes(session) })
              }
              inputProps={{ min: 1, max: 600, inputMode: 'numeric' }}
            />
          )}

          {trained && !simple && (
            <Box>
              <EffortField
                label={t('training_result_effort')}
                hint={t('training_result_effort_hint')}
                value={rpe}
                onChange={setRpe}
              />
              {checked && missingEffort && (
                <Typography variant="caption" role="alert" sx={{ color: 'error.main' }}>
                  {t('training_result_effort_needed')}
                </Typography>
              )}
            </Box>
          )}

          {trained && !simple && load !== null && (
            <Box sx={{ p: 2, borderRadius: 1.5, bgcolor: (theme) => theme.palette.background.neutral }}>
              <Typography variant="subtitle2">
                {t('training_load_real_sum', { minutes: Number(minutes) || 0, effort: rpe, load })}
              </Typography>
              {planned !== null && (
                <Typography variant="body2" sx={{ color: 'text.secondary' }}>
                  {t('training_load_planned_was', { load: planned })}
                </Typography>
              )}
            </Box>
          )}

          <TextField
            multiline
            minRows={2}
            size="small"
            label={t('training_result_notes')}
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
            inputProps={{ maxLength: 2000 }}
          />
        </Stack>
      </DialogContent>
      <DialogActions>
        {result && (
          <Button
            color="error"
            variant="soft"
            disabled={busy}
            onClick={() => run(() => clearSessionResult(session.id, workspaceId), 'training_result_cleared')}
            sx={{ mr: 'auto' }}
          >
            {t('training_result_clear')}
          </Button>
        )}
        <Button variant="soft" color="inherit" disabled={busy} onClick={onClose}>
          {t('cancel')}
        </Button>
        <LoadingButton variant="contained" loading={busy} onClick={handleSave}>
          {t('training_result_save')}
        </LoadingButton>
      </DialogActions>
    </Dialog>
  );
}
