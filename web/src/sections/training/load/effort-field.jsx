import { useId } from 'react';
import { useTranslation } from 'react-i18next';

import Box from '@mui/material/Box';
import Stack from '@mui/material/Stack';
import Button from '@mui/material/Button';
import Typography from '@mui/material/Typography';

import { EFFORTS, effortLevel } from 'src/utils/training-load';

// ----------------------------------------------------------------------

// How hard the session is for the group, in five words. Pressing the chosen one again leaves it empty.
export function EffortField({ label, hint, value, onChange }) {
  const { t } = useTranslation();
  const id = useId();
  const level = value === null || value === undefined ? null : effortLevel(value);

  return (
    <Stack spacing={1}>
      <Typography id={id} variant="subtitle2">
        {label}
      </Typography>
      <Box
        role="group"
        aria-labelledby={id}
        sx={{ gap: 0.75, display: 'grid', maxWidth: 560, gridTemplateColumns: 'repeat(5, minmax(0, 1fr))' }}
      >
        {EFFORTS.map((effort, index) => (
          <Button
            key={effort}
            type="button"
            color={index === level ? 'primary' : 'inherit'}
            variant={index === level ? 'contained' : 'soft'}
            aria-pressed={index === level}
            onClick={() => onChange(index === level ? null : effort)}
            sx={{ px: 0.5, minWidth: 0, minHeight: 48, lineHeight: 1.25, fontSize: { xs: 12, sm: 14 } }}
          >
            {t(`training_effort_${index}`)}
          </Button>
        ))}
      </Box>
      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
        {hint}
      </Typography>
    </Stack>
  );
}
