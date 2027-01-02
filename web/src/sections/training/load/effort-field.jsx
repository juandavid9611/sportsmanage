import { useId } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Typography from '@mui/material/Typography';

import { EFFORTS } from 'src/utils/training-load';

// ----------------------------------------------------------------------

// The effort of the group, 0 to 10. Pressing the chosen one again leaves it empty.
export function EffortField({ label, hint, value, onChange }) {
  const { t } = useTranslation();
  const id = useId();
  const chosen = value !== null && value !== undefined;

  return (
    <Stack spacing={1}>
      <Stack direction="row" alignItems="baseline" spacing={1}>
        <Typography id={id} variant="subtitle2">
          {label}
        </Typography>
        <Typography variant="body2" sx={{ color: 'text.secondary' }}>
          {chosen ? `${value} · ${t(`training_effort_${value}`)}` : t('training_effort_empty')}
        </Typography>
      </Stack>
      <Box
        role="group"
        aria-labelledby={id}
        sx={{ gap: 0.75, display: 'grid', maxWidth: 560, gridTemplateColumns: { xs: 'repeat(6, 1fr)', sm: 'repeat(11, 1fr)' } }}
      >
        {EFFORTS.map((effort) => (
          <Button
            key={effort}
            type="button"
            color={effort === value ? 'primary' : 'inherit'}
            variant={effort === value ? 'contained' : 'soft'}
            aria-pressed={effort === value}
            aria-label={`${effort}, ${t(`training_effort_${effort}`)}`}
            onClick={() => onChange(effort === value ? null : effort)}
            sx={{ px: 0, minWidth: 0, height: 40 }}
          >
            {effort}
          </Button>
        ))}
      </Box>
      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
        {hint}
      </Typography>
    </Stack>
  );
}
