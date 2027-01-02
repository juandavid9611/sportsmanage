import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import Typography from '@mui/material/Typography';
import LoadingButton from '@mui/lab/LoadingButton';
import DialogTitle from '@mui/material/DialogTitle';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';

import { fDate } from 'src/utils/format-time';
import { checkWeek, sessionMinutes } from 'src/utils/training-week';

// ----------------------------------------------------------------------

export function WeekSubmitDialog({ week, onClose, onSubmit }) {
  const { t } = useTranslation();
  const [sending, setSending] = useState(false);
  const { errors, hints } = checkWeek(week);

  const handleSubmit = async () => {
    setSending(true);
    await onSubmit();
    setSending(false);
  };

  const list = (items) => (
    <Stack component="ul" spacing={0.5} sx={{ m: 0, pl: 2 }}>
      {items.map((item) => (
        <li key={`${item.key}${item.sessionId || ''}`}>{t(item.key, { title: item.title })}</li>
      ))}
    </Stack>
  );

  return (
    <Dialog open fullWidth maxWidth="sm" onClose={sending ? undefined : onClose}>
      <DialogTitle>{t('training_week_submit')}</DialogTitle>
      <DialogContent>
        <Stack spacing={2}>
          {errors.length > 0 && (
            <Alert severity="error">
              <Typography variant="subtitle2">{t('training_week_submit_errors')}</Typography>
              {list(errors)}
            </Alert>
          )}
          {hints.length > 0 && (
            <Alert severity="info">
              <Typography variant="subtitle2">{t('training_week_submit_hints')}</Typography>
              {list(hints)}
            </Alert>
          )}
          {!errors.length && (
            <Typography variant="body2" sx={{ color: 'text.secondary' }}>
              {t('training_week_submit_hint')}
            </Typography>
          )}
          {week.sessions.map((session) => (
            <Stack key={session.id} direction="row" justifyContent="space-between" spacing={2}>
              <Typography variant="body2">{session.title}</Typography>
              <Typography variant="body2" noWrap sx={{ color: 'text.secondary', textTransform: 'capitalize' }}>
                {`${fDate(session.date, 'ddd D MMM')} · ${sessionMinutes(session)} min`}
              </Typography>
            </Stack>
          ))}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button variant="soft" color="inherit" disabled={sending} onClick={onClose}>
          {t('cancel')}
        </Button>
        <LoadingButton variant="contained" loading={sending} disabled={errors.length > 0} onClick={handleSubmit}>
          {t('training_week_submit')}
        </LoadingButton>
      </DialogActions>
    </Dialog>
  );
}
