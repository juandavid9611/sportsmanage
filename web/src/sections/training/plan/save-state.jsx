import { useTranslation } from 'react-i18next';

import Alert from '@mui/material/Alert';
import Button from '@mui/material/Button';
import Typography from '@mui/material/Typography';

// ----------------------------------------------------------------------

const SAVE_TEXT = {
  saved: 'training_week_saved',
  dirty: 'training_week_saving',
  saving: 'training_week_saving',
  error: 'training_week_save_error',
  conflict: 'training_week_conflict',
};

// `state`: the one of useAutosave.
export function SaveState({ state }) {
  const { t } = useTranslation();
  return (
    <Typography
      variant="caption"
      role="status"
      sx={{ color: ['error', 'conflict'].includes(state) ? 'error.main' : 'text.secondary' }}
    >
      {t(SAVE_TEXT[state])}
    </Typography>
  );
}

export function SaveProblem({ state, onRetry, onReload }) {
  const { t } = useTranslation();
  if (state === 'conflict')
    return (
      <Alert
        severity="warning"
        action={
          <Button size="small" color="inherit" onClick={onReload}>
            {t('training_week_conflict_reload')}
          </Button>
        }
      >
        {t('training_week_conflict_hint')}
      </Alert>
    );
  if (state === 'error')
    return (
      <Alert
        severity="error"
        action={
          <Button size="small" color="inherit" onClick={onRetry}>
            {t('training_week_retry')}
          </Button>
        }
      >
        {t('training_week_save_error_hint')}
      </Alert>
    );
  return null;
}
