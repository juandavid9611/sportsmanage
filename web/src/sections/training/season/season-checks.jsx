import { useTranslation } from 'react-i18next';

import Alert from '@mui/material/Alert';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';

// ----------------------------------------------------------------------

// `checks`: what checkSeason or checkMesocycle answer.
export function SeasonChecks({ checks }) {
  const { t } = useTranslation();
  const list = (severity, title, items) =>
    items.length > 0 && (
      <Alert severity={severity}>
        <Typography variant="subtitle2">{t(title)}</Typography>
        <Stack component="ul" spacing={0.5} sx={{ m: 0, pl: 2 }}>
          {items.map(({ key, id, ...values }) => (
            <li key={`${key}${id || ''}`}>{t(key, values)}</li>
          ))}
        </Stack>
      </Alert>
    );
  return (
    <Stack spacing={2}>
      {list('error', 'training_week_submit_errors', checks.errors)}
      {list('info', 'training_week_submit_hints', checks.hints)}
      {!checks.errors.length && !checks.hints.length && (
        <Alert severity="success">{t('season_check_ready')}</Alert>
      )}
    </Stack>
  );
}
